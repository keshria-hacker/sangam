"""Standalone black-box probe for FIX7-SCREENS (screens + mobile).

New angles vs fix2-6 (which covered 390px CLS/overflow/targets):
360px + 430px + landscape 844x390 + 640px (desktop 200% zoom) all
36 screens: overflow, clipped button/label text, small targets,
unnamed controls, aria-expanded/selected mismatches, horizontal
scrollers, tiny text, duplicate ids, raw junk. Plus per-screen API
request count + duplicate URLs on open and on re-open (mobile
latency), and typed words surviving tab switch away/back.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix7_screens.py
     F7_FEATS=home,work.email  (subset)   F7_VPS=360,430,land,zoom,desk
"""

from __future__ import annotations

import collections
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
    "home", "work", "create", "knowledge", "library", "settings",
    "work.agents", "work.code", "work.workflows", "work.activity",
    "work.artifacts", "work.security", "work.engineering", "work.calendar",
    "work.email", "work.automations", "work.night", "work.devqa",
    "create.documents", "create.diagrams", "create.image", "create.voice",
    "create.design", "create.poster", "create.media", "create.studio",
    "create.data", "knowledge.files", "knowledge.research",
    "knowledge.projects", "settings.models", "library.skills", "library.mcp",
    "library.extensions", "library.templates", "library.reference",
]
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def copyfile(self, s, o):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(s, o)


def api(base, path, data=None, token=None):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method="POST" if data is not None else "GET",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


METRICS = r"""() => {
  const vis = el => { try { return el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})
    && el.getBoundingClientRect().width>0 && el.getBoundingClientRect().height>0; } catch(e){ return false; } };
  const bodies=[...document.querySelectorAll('.tool-tab-body')].filter(vis);
  const body=bodies[bodies.length-1]||document.body;
  const name=el=>(el.getAttribute('aria-label')||el.getAttribute('title')||el.innerText||el.textContent||el.value||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,50);
  const ctrls=[...document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')].filter(vis);
  const small=ctrls.filter(el=>{const r=el.getBoundingClientRect();
      if(['checkbox','radio','range','hidden','file'].includes(el.type))return false;
      if(el.tagName==='A'&&el.closest('p,li,td,.md-body'))return false;
      return r.height<44||r.width<24;})
    .map(el=>{const r=el.getBoundingClientRect();return (name(el)||el.tagName+'.'+(el.className||'').toString().slice(0,30))+' '+Math.round(r.width)+'x'+Math.round(r.height);});
  const unnamed=ctrls.filter(el=>!name(el)&&!el.placeholder&&el.type!=='file'&&!el.closest('label')
      &&!(el.id&&document.querySelector(`label[for="${CSS.escape(el.id)}"]`)))
    .map(el=>el.tagName+'.'+(el.className||'').toString().slice(0,40)+' type='+(el.type||''));
  // clipped control text: content wider than box and not scrollable
  const clipped=[...body.querySelectorAll('button,label,h1,h2,h3,.tab-label,summary')]
    .filter(el=>vis(el)&&!el.classList.contains('sg-dup-title'))
    .filter(el=>el.scrollWidth>el.clientWidth+3 && getComputedStyle(el).overflowX!=='auto'
      && getComputedStyle(el).overflowX!=='scroll' && (el.innerText||'').trim())
    .map(el=>(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,40)+' sw'+el.scrollWidth+'>cw'+el.clientWidth
      +' title='+(el.title?'y':'n'));
  const overflowEls=[...body.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;
      const r=el.getBoundingClientRect(); return r.width>0&&(r.right>innerWidth+2||r.left<-2);})
    .slice(0,8).map(el=>(el.className||el.tagName).toString().slice(0,40)+' r'+Math.round(el.getBoundingClientRect().right)+' l'+Math.round(el.getBoundingClientRect().left)+' '+(el.innerText||'').trim().slice(0,30));
  const ids={}; [...document.querySelectorAll('[id]')].forEach(el=>{if(vis(el))ids[el.id]=(ids[el.id]||0)+1;});
  const dupIds=Object.entries(ids).filter(([,c])=>c>1).map(([i,c])=>i+'x'+c);
  // aria-expanded=true but controlled region hidden (or vice versa)
  const ariaBad=[];
  for(const el of document.querySelectorAll('[aria-expanded]')){ if(!vis(el))continue;
    const cid=el.getAttribute('aria-controls'); if(!cid)continue;
    const region=document.getElementById(cid); if(!region) { ariaBad.push(name(el)+' controls-missing#'+cid); continue; }
    const open=el.getAttribute('aria-expanded')==='true';
    // inert region = closed drawer, correctly out of the a11y tree
    if(region.closest('[inert]')) continue;
    if(open!==vis(region)) ariaBad.push(name(el)+' expanded='+open+' regionVis='+vis(region));
  }
  const selTabs=[...document.querySelectorAll('[role="tab"][aria-selected="true"]')].filter(vis)
    .map(el=>(el.innerText||'').trim().slice(0,30));
  const hscroll=[...body.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;
      const s=getComputedStyle(el); return /(auto|scroll)/.test(s.overflowX)&&el.scrollWidth>el.clientWidth+24;})
    .slice(0,6).map(el=>(el.className||el.tagName).toString().slice(0,40)+' +'+(el.scrollWidth-el.clientWidth)+' tab='+el.tabIndex);
  const tiny=[...body.querySelectorAll('p,span,li,td,label,button')].filter(vis)
    .filter(el=>parseFloat(getComputedStyle(el).fontSize)<11 && (el.innerText||'').trim().length>3
      && ![...el.children].some(c=>vis(c)&&(c.innerText||'').trim()))
    .slice(0,6).map(el=>(el.innerText||'').trim().slice(0,35)+' '+getComputedStyle(el).fontSize);
  const inputs=[...body.querySelectorAll('input,select,textarea')].filter(vis);
  const smallFont=inputs.filter(el=>parseFloat(getComputedStyle(el).fontSize)<16)
    .map(el=>(name(el)||el.placeholder||el.id)+' '+getComputedStyle(el).fontSize);
  const text=(body.innerText||'').replace(/\s+/g,' ').trim();
  // fixed/sticky bars covering a big slice of a short viewport
  const fixed=[...document.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;
      const p=getComputedStyle(el).position; if(p!=='fixed'&&p!=='sticky')return false;
      const r=el.getBoundingClientRect(); return r.height>innerHeight*0.45 && r.width>innerWidth*0.5;})
    .slice(0,4).map(el=>(el.className||el.tagName).toString().slice(0,40)+' '+Math.round(el.getBoundingClientRect().height)+'/'+innerHeight);
  return {len:text.length, overflow:document.documentElement.scrollWidth-innerWidth,
    overflowEls, small:small.slice(0,10), smallCount:small.length,
    unnamed:unnamed.slice(0,8), clipped:clipped.slice(0,8), dupIds:dupIds.slice(0,6),
    ariaBad:ariaBad.slice(0,6), selTabs, hscroll, tiny, smallFont:smallFont.slice(0,6),
    fixed, title:document.title,
    focus:(document.activeElement?.id||document.activeElement?.tagName||''),
    heading:(body.querySelector('h1,h2')?.innerText||'').trim().slice(0,50),
    rawHits:(text.match(/\[object|undefined|NaN|TypeError|Failed to fetch|\bnull\b/g)||[]).slice(0,5),
    textHead:text.slice(0,160)};
}"""


def show(page, feat, wait=1400):
    page.evaluate(
        f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)}); }}"
    )
    page.wait_for_timeout(wait)


def run(furl, burl):  # noqa: PLR0912 - one flag per defect class
    api(burl, "/api/auth/register",
        {"username": "fix7probe", "password": "Probe-Test-Password-123"})
    feats = os.environ.get("F7_FEATS", "").split(",") if os.environ.get("F7_FEATS") else FEATURES
    vps = {"360": (360, 740, True), "430": (430, 932, True),
           "land": (844, 390, True), "zoom": (640, 900, False),
           "desk": (1280, 900, False)}
    want = os.environ.get("F7_VPS", "360,430,land,zoom").split(",")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for vpname in want:
            w, h, touch = vps[vpname]
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=touch, is_mobile=touch,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            page = ctx.new_page()
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith((furl + "/", burl + "/"))
                       else route.abort())
            errs = []
            page.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:160]))
            reqs = []
            page.on("request", lambda r, reqs=reqs: reqs.append(r.url) if "/api/" in r.url else None)
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1000)
            page.get_by_role("button", name="Begin").click()
            page.wait_for_timeout(500)
            page.locator("#authUsername").fill("fix7probe")
            page.locator("#authPassword").fill("Probe-Test-Password-123")
            page.locator("#authSubmit").click()
            page.wait_for_timeout(2500)
            for feat in feats:
                before = len(reqs)
                show(page, feat)
                opened = reqs[before:]
                m = page.evaluate(METRICS)
                dup = [u.split("/api/")[-1].split("?")[0] + "x" + str(c)
                       for u, c in collections.Counter(
                           u.split("?")[0] for u in opened).items() if c > 1]
                flags = []
                if m["overflow"] > 1:
                    flags.append(f"OVERFLOW {m['overflow']} {m['overflowEls'][:3]}")
                if touch and m["smallCount"]:
                    flags.append(f"SMALL {m['smallCount']} {m['small'][:6]}")
                if m["unnamed"]:
                    flags.append(f"UNNAMED {m['unnamed'][:4]}")
                if m["clipped"]:
                    flags.append(f"CLIPPED {m['clipped'][:5]}")
                if m["dupIds"]:
                    flags.append(f"DUPID {m['dupIds']}")
                if m["ariaBad"]:
                    flags.append(f"ARIA {m['ariaBad']}")
                if m["rawHits"]:
                    flags.append(f"RAW {m['rawHits']}")
                if m["len"] < 50:
                    flags.append(f"THIN len={m['len']} {m['textHead']}")
                if touch and m["smallFont"]:
                    flags.append(f"SMALLFONT {m['smallFont'][:4]}")
                print(f"[{vpname}] {feat} len={m['len']} api={len(opened)}"
                      f"{' dup='+str(dup) if dup else ''} focus={m['focus']}"
                      f" sel={m['selTabs']} title='{m['title']}' head='{m['heading']}'")
                for f in flags:
                    print(f"    !! {f}")
                if m["hscroll"]:
                    print(f"    hscroll {m['hscroll']}")
                if m["tiny"]:
                    print(f"    tiny {m['tiny']}")
                if m["fixed"]:
                    print(f"    fixed-big {m['fixed']}")
            print(f"[{vpname}] pageerrors={errs[:5]}")
            # Typed words survive tab switch away/back (owner path).
            if vpname in ("360", "desk"):
                typed_checks(page, vpname)
            if vpname == "360":
                targeted_checks(page, reqs)
            ctx.close()
        browser.close()
    bad = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} checks pass; fails={bad}")


def typed_checks(page, vpname):
    """Type into a visible text field, switch to Home tab, click back."""
    for feat in ["knowledge.files", "library.templates", "work.workflows",
                 "create.documents", "settings.models", "work.email"]:
        show(page, feat, 1800)
        info = page.evaluate("""() => {
          const bodies=[...document.querySelectorAll('.tool-tab-body')]
            .filter(el=>el.checkVisibility()&&el.getBoundingClientRect().width>0);
          const body=bodies[bodies.length-1]; if(!body) return null;
          const inp=[...body.querySelectorAll('input[type="text"],input[type="search"],input:not([type]),textarea')]
            .find(el=>el.checkVisibility()&&el.getBoundingClientRect().width>60&&!el.disabled&&!el.readOnly);
          if(!inp) return {none:true};
          inp.focus(); inp.value='typed words stay 123';
          inp.dispatchEvent(new Event('input',{bubbles:true}));
          return {id:inp.id, ph:inp.placeholder||'', tab:document.querySelector('[role="tab"][aria-selected="true"]')?.dataset?.tabId||''};
        }""")
        if not info or info.get("none"):
            print(f"  typed {vpname} {feat}: no text field")
            continue
        show(page, "home", 1200)
        # back via the tab strip element if present, else showTool again
        back = page.evaluate(f"""async () => {{
          const t=document.querySelector('[data-tab-id={json.dumps(info.get("tab") or "")}]');
          if(t){{ t.click(); return 'tab-click'; }}
          const m=await import('/js/features/tabs/tabs.js');
          m.showTool({json.dumps(feat)}); return 'showTool';
        }}""")
        page.wait_for_timeout(1200)
        val = page.evaluate("""() => {
          const bodies=[...document.querySelectorAll('.tool-tab-body')]
            .filter(el=>el.checkVisibility()&&el.getBoundingClientRect().width>0);
          const body=bodies[bodies.length-1]; if(!body) return 'no-body';
          const inp=[...body.querySelectorAll('input,textarea')]
            .find(el=>el.value==='typed words stay 123');
          return inp ? 'kept' : 'LOST: '+[...body.querySelectorAll('input,textarea')]
            .slice(0,4).map(el=>(el.id||el.placeholder||'?')+'='+JSON.stringify(el.value)).join(' ');
        }""")
        check(f"{vpname}: typed words survive switch ({feat}, back via {back})",
              val == "kept", f"{info} -> {val}")


def targeted_checks(page, reqs):
    """FIX7 defect pins: tab ARIA, unnamed Skills button, duplicate
    requests, Activity request count, grouped More label."""
    show(page, "work.night", 1800)
    more = page.evaluate("""() => [...document.querySelectorAll('button')]
      .filter(el=>el.checkVisibility()&&/More/.test(el.innerText||''))
      .map(el=>(el.innerText||'').trim().slice(0,40))""")
    check("grouped More names active Night work section",
          any("Night" in m for m in more), str(more))
    tab_aria = page.evaluate("""() => [...document.querySelectorAll('#tabStrip [role="tab"]')]
      .map(el=>({t:(el.innerText||'').trim().slice(0,20),
        exp:el.getAttribute('aria-expanded'), pop:el.getAttribute('aria-haspopup'),
        sel:el.getAttribute('aria-selected')}))""")
    check("tabs carry no aria-expanded/haspopup while menu closed",
          all(x["exp"] is None and x["pop"] is None for x in tab_aria), str(tab_aria))
    show(page, "library.skills", 2600)
    unnamed = page.evaluate("""() => [...document.querySelectorAll('button')]
      .filter(el=>el.checkVisibility()&&el.getBoundingClientRect().width>0
        &&!(el.getAttribute('aria-label')||el.title||(el.textContent||'').trim()))
      .map(el=>el.outerHTML.slice(0,220))""")
    check("no unnamed buttons on Skills", not unnamed, str(unnamed))
    before = len(reqs)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    boot = [u.split("/api/")[-1] for u in reqs[before:]]
    boot_dup = [u + "x" + str(c) for u, c in collections.Counter(
        u.split("?")[0] for u in boot).items() if c > 1]
    print(f"  requests boot/reload: {len(boot)} {boot}")
    check("reload boot has no duplicate API requests", not boot_dup,
          str(boot_dup))
    for feat in ["work", "create.media", "work.artifacts", "knowledge",
                 "work.activity"]:
        # fresh tab each time would need a reload; instead close and
        # reopen via showTool after switching away is mount-cached, so
        # measure a reload+open and subtract the boot set by name.
        before = len(reqs)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        show(page, feat, 2200)
        opened = [u.split("/api/")[-1] for u in reqs[before:]]
        dup = [u + "x" + str(c) for u, c in collections.Counter(
            u.split("?")[0] for u in opened).items() if c > 1]
        print(f"  requests {feat}: {len(opened)} {opened}")
        screen_dup = [d for d in dup
                      if not d.startswith(("settings/providers", "approvals/strip"))]
        check(f"{feat} open has no duplicate API requests", not screen_dup,
              str(dup))
        if feat == "work.activity":
            check("activity open fires no quality-loop requests (deferred)",
                  not any(u.startswith("quality-loop") for u in opened),
                  str(opened))
    show(page, "work.code", 1800)
    clipped = page.evaluate("""() => { const el=document.querySelector('.ca-iter');
      if(!el) return null; const sel=el.querySelector('select');
      const r=el.getBoundingClientRect(), sr=sel.getBoundingClientRect();
      return {sw:el.scrollWidth, cw:el.clientWidth,
        label:[Math.round(r.x),Math.round(r.width)],
        select:[Math.round(sr.x),Math.round(sr.width)],
        flex:getComputedStyle(el).flex, selFlex:getComputedStyle(sel).flex,
        parentW:Math.round(el.parentElement.getBoundingClientRect().width)}; }""")
    check("code Max steps label not clipped at 360",
          bool(clipped) and clipped["sw"] <= clipped["cw"] + 3, str(clipped))

def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix7-") as tmp:
        snap = Path(tmp)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"], cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new if p.endswith((".py", ".js")))
        for rel in filter(None, dict.fromkeys(paths)):
            src = ROOT / rel
            if src.is_file():
                d = snap / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, d)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        furl = f"http://127.0.0.1:{frontend.server_port}"
        falias = f"http://localhost:{frontend.server_port}"
        burl = f"http://127.0.0.1:{port}"
        bcwd = snap / "backend-cwd"
        bcwd.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
                   PYTHONPATH=str(snap / "mainfiles"),
                   MASTER_KEY=Fernet.generate_key().decode(),
                   DATABASE_URL=f"sqlite+aiosqlite:///{snap}/probe.db",
                   ALLOWED_ORIGINS=json.dumps([furl, falias]),
                   FEATURE_MCP="false", OLLAMA_AUTO_START="false",
                   VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
                   IMAGE_GEN_ENGINE="none")
        Path("/dev/shm/f7s").mkdir(parents=True, exist_ok=True)
        log = Path("/dev/shm/f7s/backend.log").open("w")  # noqa: SIM115
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=port)],
            cwd=bcwd, env=env, stdout=log, stderr=subprocess.STDOUT)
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
            run(furl, burl)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log.close()
            frontend.shutdown()


if __name__ == "__main__":
    main()


