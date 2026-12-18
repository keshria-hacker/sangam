"""Standalone black-box probe for FIX7-UIUX (design/UX/a11y).

New angles vs fix2-7 screens (overflow/targets/requests): measured
WCAG contrast of every visible text leaf (light + dark, effective
background composited through ancestors), heading order, landmarks,
form-label association (placeholder-only), positive tabindex,
aria-hidden focusables, nested interactives, img/canvas/svg naming,
focus-visible indicator on a real Tab walk, reduced-motion
emulation, welcome+login screens, and 360/390/430/1280/landscape/
640 (200% zoom) overflow+targets re-check on the chat/home surfaces.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix7_uiux.py
     F7U_FEATS=home,settings  F7U_MODE=audit|pins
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
        method="POST" if data is not None else "GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


AUDIT = r"""() => {
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]')
      && !el.classList.contains('sr-only') && !el.closest('.sr-only'); }
    catch(e){ return false; } };
  const parse = c => { const m=(c||'').match(/rgba?\(([^)]+)\)/); if(!m) return null;
    const p=m[1].split(',').map(Number); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const over = (f,b) => ({r:f.r*f.a+b.r*(1-f.a), g:f.g*f.a+b.g*(1-f.a),
                          b:f.b*f.a+b.b*(1-f.a), a:1});
  const lum = c => { const f=v=>{v/=255; return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
    return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const ratio = (a,b) => { const x=lum(a),y=lum(b);
    return (Math.max(x,y)+0.05)/(Math.min(x,y)+0.05); };
  const effBg = el => { // composite ancestor backgrounds over page ground
    let stack=[], node=el, img=false;
    while(node && node!==document.documentElement){
      const s=getComputedStyle(node);
      if(s.backgroundImage && s.backgroundImage!=='none') img=true;
      const c=parse(s.backgroundColor); if(c && c.a>0) stack.push(c);
      if(c && c.a>=0.999) break;
      node=node.parentElement; }
    let base = parse(getComputedStyle(document.body).backgroundColor);
    if(!base || base.a<1) base={r:255,g:255,b:255,a:1};
    let out=base; for(let i=stack.length-1;i>=0;i--) out=over(stack[i],out);
    return {bg:out, img}; };
  const name = el => (el.getAttribute('aria-label')||el.getAttribute('title')
    ||el.innerText||el.textContent||el.value||'').trim().replace(/\s+/g,' ').slice(0,45);
  // --- contrast: visible leaf text (direct text node) ---
  const lowC=[], seen=new Set(); let textEls=0, minRatio=99;
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)) continue;
    const direct=[...el.childNodes].some(n=>n.nodeType===3 && n.textContent.trim().length>1);
    if(!direct) continue;
    if(el.closest('svg') || el.classList.contains('poster-layer-text')) continue; // canvas content: colour pair is sibling layers/user choice
    const s=getComputedStyle(el);
    if(el.disabled || el.getAttribute('aria-disabled')==='true') continue;
    const fg=parse(s.color); if(!fg) continue;
    const {bg,img}=effBg(el);
    const effFg = fg.a<1 ? over(fg,bg) : fg;
    const r=ratio(effFg,bg); textEls++;
    const size=parseFloat(s.fontSize), bold=parseInt(s.fontWeight)>=700;
    const large = size>=24 || (size>=18.66 && bold);
    const need = large?3:4.5;
    if(r<minRatio) minRatio=r;
    if(r<need-0.02){
      const key=name(el)+'|'+s.color+'|'+Math.round(r*100);
      if(!seen.has(key)){ seen.add(key);
        lowC.push(name(el)+' '+r.toFixed(2)+'<'+need+' '+size+'px fg='+s.color
          +' cls='+(el.className||'').toString().slice(0,35)+(img?' bgimg':'') ); } }
  }
  // placeholder contrast (pseudo-element)
  const lowPh=[];
  for(const el of document.querySelectorAll('input[placeholder],textarea[placeholder]')){
    if(!vis(el)) continue;
    const s=getComputedStyle(el,'::placeholder'); const fg=parse(s.color);
    if(!fg) continue; const {bg}=effBg(el);
    const r=ratio(fg.a<1?over(fg,bg):fg,bg);
    if(r<4.48) lowPh.push((el.placeholder||'').slice(0,35)+' '+r.toFixed(2)+' fg='+s.color);
  }
  // --- structure ---
  const heads=[...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
    .map(el=>({lvl:+el.tagName[1], t:(el.innerText||'').trim().slice(0,40)}));
  let skips=[]; for(let i=1;i<heads.length;i++)
    if(heads[i].lvl>heads[i-1].lvl+1) skips.push(heads[i-1].lvl+'>'+heads[i].lvl+' '+heads[i].t);
  const h1s=heads.filter(h=>h.lvl===1);
  const landmarks=[...document.querySelectorAll('main,[role="main"],nav,[role="navigation"],header,footer,aside,[role="complementary"],[role="banner"],[role="contentinfo"]')]
    .filter(vis).map(el=>el.tagName.toLowerCase()+':'+(el.getAttribute('aria-label')||''));
  const navNames=landmarks.filter(l=>l.startsWith('nav'));
  const dupNav=navNames.filter((v,i)=>navNames.indexOf(v)!==i);
  // form labels
  const phOnly=[], unlabelled=[];
  for(const el of document.querySelectorAll('input,select,textarea')){
    if(!vis(el) || ['hidden','submit','button','checkbox','radio','file','range','color'].includes(el.type)) continue;
    const labelled = el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')
      || el.closest('label') || (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
    if(!labelled){ (el.placeholder?phOnly:unlabelled)
      .push((el.placeholder||el.id||el.className||el.tagName).toString().slice(0,45)); } }
  const posTab=[...document.querySelectorAll('[tabindex]')].filter(el=>vis(el)&&el.tabIndex>0)
    .map(el=>name(el)+' ti='+el.tabIndex);
  const ariaHiddenFocus=[...document.querySelectorAll('[aria-hidden="true"]')]
    .flatMap(el=>[...el.querySelectorAll('button,a[href],input,select,textarea,[tabindex]')])
    .filter(el=>el.tabIndex>=0 && !el.disabled && el.getBoundingClientRect().width>0
      && getComputedStyle(el).visibility!=='hidden' && !el.closest('[inert]'))
    .map(el=>name(el)||el.tagName);
  const nested=[...document.querySelectorAll('button,a[href],[role="button"]')].filter(vis)
    .filter(el=>el.querySelector('button,a[href],input,select,textarea,[role="button"]'))
    .map(el=>name(el));
  const imgNoAlt=[...document.querySelectorAll('img')].filter(el=>vis(el)&&!el.hasAttribute('alt'))
    .map(el=>(el.src||'').slice(-40));
  const canvasNoName=[...document.querySelectorAll('canvas')].filter(el=>vis(el)
    &&!el.getAttribute('aria-label')&&!el.getAttribute('role')&&!(el.textContent||'').trim())
    .map(el=>(el.className||'canvas').toString().slice(0,35));
  const svgNoHide=[...document.querySelectorAll('svg')].filter(el=>vis(el)
    && el.getAttribute('aria-hidden')!=='true' && !el.getAttribute('aria-label')
    && !el.closest('[role="img"]')
    && el.getAttribute('role')!=='img' && !el.querySelector('title'))
    .map(el=>(el.className.baseVal||'svg').toString().slice(0,35));
  const iframeNoTitle=[...document.querySelectorAll('iframe')].filter(el=>vis(el)&&!el.title)
    .map(el=>(el.src||'').slice(0,40));
  const roleBtnNoTab=[...document.querySelectorAll('[role="button"]')].filter(el=>vis(el)&&el.tabIndex<0)
    .map(el=>name(el));
  const tightLeading=[...document.querySelectorAll('p,li,td')].filter(vis)
    .filter(el=>{const s=getComputedStyle(el); const lh=parseFloat(s.lineHeight);
      return (el.innerText||'').trim().length>60 && lh>0 && lh/parseFloat(s.fontSize)<1.25;})
    .slice(0,4).map(el=>(el.innerText||'').trim().slice(0,35));
  const small=[...document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')]
    .filter(vis).filter(el=>{const r=el.getBoundingClientRect();
      if(['checkbox','radio','range','hidden','file'].includes(el.type))return false;
      if(el.tagName==='A'&&el.closest('p,li,td,.md-body'))return false;
      return r.height<44||r.width<24;})
    .map(el=>{const r=el.getBoundingClientRect();
      return (name(el)||el.tagName)+' '+Math.round(r.width)+'x'+Math.round(r.height);});
  return {lowC:lowC.slice(0,14), lowCCount:lowC.length, textEls,
    minRatio:Math.round(minRatio*100)/100, lowPh:lowPh.slice(0,8),
    heads:heads.slice(0,10), skips:skips.slice(0,5), h1Count:h1s.length,
    landmarks, dupNav, phOnly:phOnly.slice(0,8), unlabelled:unlabelled.slice(0,8),
    posTab:posTab.slice(0,6), ariaHiddenFocus:ariaHiddenFocus.slice(0,6),
    nested:nested.slice(0,6), imgNoAlt, canvasNoName:canvasNoName.slice(0,6),
    svgNoHide:svgNoHide.slice(0,6), iframeNoTitle, roleBtnNoTab:roleBtnNoTab.slice(0,6),
    tightLeading, small:small.slice(0,8), smallCount:small.length,
    overflow:document.documentElement.scrollWidth-innerWidth,
    lang:document.documentElement.lang, title:document.title};
}"""


def show(page, feat, wait=1500):
    page.evaluate(
        f"async () => {{ const m=await import('/js/features/tabs/tabs.js');"
        f" m.showTool({json.dumps(feat)}); }}")
    page.wait_for_timeout(wait)


def report(tag, m):  # noqa: PLR0912 — one branch per defect class
    flags = []
    if m["lowCCount"]:
        flags.append(f"CONTRAST x{m['lowCCount']} {m['lowC'][:6]}")
    if m["lowPh"]:
        flags.append(f"PLACEHOLDER-CONTRAST {m['lowPh'][:4]}")
    if m["skips"]:
        flags.append(f"HEADING-SKIP {m['skips']}")
    if m["h1Count"] > 1:
        flags.append(f"MULTI-H1 x{m['h1Count']}")
    if m["dupNav"]:
        flags.append(f"DUP-NAV {m['dupNav']}")
    if m["phOnly"]:
        flags.append(f"PLACEHOLDER-ONLY-LABEL {m['phOnly']}")
    if m["unlabelled"]:
        flags.append(f"UNLABELLED {m['unlabelled']}")
    if m["posTab"]:
        flags.append(f"POS-TABINDEX {m['posTab']}")
    if m["ariaHiddenFocus"]:
        flags.append(f"ARIA-HIDDEN-FOCUSABLE {m['ariaHiddenFocus']}")
    if m["nested"]:
        flags.append(f"NESTED-INTERACTIVE {m['nested']}")
    if m["imgNoAlt"]:
        flags.append(f"IMG-NO-ALT {m['imgNoAlt']}")
    if m["canvasNoName"]:
        flags.append(f"CANVAS-NO-NAME {m['canvasNoName']}")
    if m["svgNoHide"]:
        flags.append(f"SVG-NO-HIDE {m['svgNoHide']}")
    if m["iframeNoTitle"]:
        flags.append(f"IFRAME-NO-TITLE {m['iframeNoTitle']}")
    if m["roleBtnNoTab"]:
        flags.append(f"ROLE-BTN-NO-TAB {m['roleBtnNoTab']}")
    if m["tightLeading"]:
        flags.append(f"TIGHT-LEADING {m['tightLeading']}")
    if m["overflow"] > 1:
        flags.append(f"OVERFLOW {m['overflow']}")
    print(f"[{tag}] text={m['textEls']} minRatio={m['minRatio']} "
          f"h1={m['h1Count']} landmarks={m['landmarks'][:6]} "
          f"small={m['smallCount']} {m['small'][:4]}")
    for f in flags:
        print(f"    !! {f}")
    return flags


def login(page, furl, burl, user="fix7uiux"):
    page.goto(furl, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1000)
    return page


def run(furl, burl):  # noqa: PLR0912 — linear probe journey, branches are the checks
    api(burl, "/api/auth/register",
        {"username": "fix7uiux", "password": "Probe-Test-Password-123"})
    feats = (os.environ.get("F7U_FEATS", "").split(",")
             if os.environ.get("F7U_FEATS") else FEATURES)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        # ---- welcome + login, 360 + 1280, light ----
        for w, h, touch in [(360, 740, True), (1280, 900, False)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=touch, is_mobile=touch,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:140]))
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1200)
            report(f"welcome-{w}", page.evaluate(AUDIT))
            page.get_by_role("button", name="Begin").click()
            page.wait_for_timeout(600)
            report(f"login-{w}", page.evaluate(AUDIT))
            auto = page.evaluate("""() => [...document.querySelectorAll('input')]
              .filter(el=>el.checkVisibility()).map(el=>el.id+':'+(el.autocomplete||'NONE')
                +':'+el.type)""")
            print(f"    login inputs autocomplete: {auto}")
            if w == 360:
                auth_h = page.evaluate("""() => ['authSubmit','authForgotBtn']
                  .map(id=>{const el=document.getElementById(id);
                    return id+' '+Math.round(el.getBoundingClientRect().height);})""")
                check("sign-in + forgot targets >=44px at 360",
                      all(int(x.rsplit(' ', 1)[1]) >= 44 for x in auth_h),
                      str(auth_h))
            page.locator("#authUsername").fill("fix7uiux")
            page.locator("#authPassword").fill("Probe-Test-Password-123")
            page.locator("#authSubmit").click()
            page.wait_for_timeout(2800)
            print(f"    pageerrors={errs[:3]}")
            if w == 1280:
                main_ctx, main_page = ctx, page
            else:
                # 390/430/landscape/zoom overflow+targets on home+chat
                for vw, vh in [(390, 844), (430, 932), (844, 390)]:
                    page.set_viewport_size({"width": vw, "height": vh})
                    page.wait_for_timeout(700)
                    m = page.evaluate(AUDIT)
                    print(f"[chat-{vw}x{vh}] overflow={m['overflow']} "
                          f"small={m['smallCount']} {m['small'][:5]} "
                          f"contrastLow={m['lowCCount']}")
                ctx.close()
        page = main_page
        # ---- every screen, light, 1280 ----
        all_flags = {}
        for feat in feats:
            show(page, feat)
            flags = report(f"light {feat}", page.evaluate(AUDIT))
            if flags:
                all_flags[feat] = flags
        # ---- dark theme, every screen contrast ----
        page.evaluate("() => document.documentElement.setAttribute('data-theme','dark')")
        page.wait_for_timeout(400)
        for feat in feats:
            show(page, feat, 900)
            m = page.evaluate(AUDIT)
            print(f"[dark {feat}] text={m['textEls']} minRatio={m['minRatio']} "
                  f"lowC={m['lowCCount']} {m['lowC'][:5]} lowPh={m['lowPh'][:3]}")
        page.evaluate("() => document.documentElement.setAttribute('data-theme','light')")
        # ---- 640px = desktop 200% zoom, subset ----
        page.set_viewport_size({"width": 640, "height": 900})
        for feat in ["home", "settings", "work.email", "create.documents"]:
            show(page, feat, 1200)
            m = page.evaluate(AUDIT)
            print(f"[zoom640 {feat}] overflow={m['overflow']} small={m['smallCount']} "
                  f"{m['small'][:5]} lowC={m['lowCCount']}")
        page.set_viewport_size({"width": 1280, "height": 900})
        # ---- keyboard Tab walk on home ----
        show(page, "home", 1500)
        page.evaluate("() => { document.body.focus(); }")
        page.keyboard.press("Tab")
        walk = []
        for _ in range(45):
            info = page.evaluate("""() => { const el=document.activeElement;
              if(!el || el===document.body) return {body:true};
              const s=getComputedStyle(el), r=el.getBoundingClientRect();
              return {tag:el.tagName, name:(el.getAttribute('aria-label')||el.innerText
                ||el.value||el.placeholder||'').trim().replace(/\\s+/g,' ').slice(0,40),
                outline:s.outlineWidth+' '+s.outlineStyle, shadow:s.boxShadow.slice(0,40),
                fv:el.matches(':focus-visible'), x:Math.round(r.x), y:Math.round(r.y),
                after:(()=>{const a=getComputedStyle(el,'::after');
                  return a.boxShadow!=='none'||a.backgroundColor!=='rgba(0, 0, 0, 0)';})(),
                w:Math.round(r.width), h:Math.round(r.height),
                hidden:!el.checkVisibility()}; }""")
            walk.append(info)
            page.keyboard.press("Tab")
            page.wait_for_timeout(60)
        for i, s in enumerate(walk):
            print(f"    tab{i}: {s}")
        no_ind = [s for s in walk if not s.get("body") and s.get("fv")
                  and (s["outline"].startswith("0px") or "none" in s["outline"])
                  and s["shadow"] == "none" and not s.get("after")]
        check("tab walk: every focus-visible stop shows an indicator",
              not no_ind, str(no_ind[:5]))
        check("tab walk: no hidden element receives focus",
              not any(s.get("hidden") for s in walk), "")
        # ---- command palette keyboard journey ----
        page.keyboard.press("Control+p")
        page.wait_for_timeout(900)
        pal = page.evaluate("""() => { const d=document.querySelector(
            '[role="dialog"],.palette,.command-palette');
          return {open:!!(d&&d.checkVisibility()),
            focus:(document.activeElement?.placeholder||document.activeElement?.tagName||''),
            label:document.activeElement?.getAttribute?.('aria-label')||''}; }""")
        print(f"    palette: {pal}")
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        after = page.evaluate("""() => ({focus:document.activeElement?.tagName,
          name:(document.activeElement?.getAttribute?.('aria-label')
            ||document.activeElement?.innerText||'').trim().slice(0,40)})""")
        print(f"    after palette Escape focus: {after}")
        # ---- interaction pins: menus, palette trap, composer targets ----
        pal2 = page.evaluate("""() => { const d=[...document.querySelectorAll(
            '[role="dialog"],[role="listbox"],.palette,.command-palette')]
            .find(el=>el.checkVisibility());
          return d ? {cls:(d.className||'').toString().slice(0,50),
            label:d.getAttribute('aria-label')||'', role:d.getAttribute('role')} : null; }""")
        print(f"    palette dialog after Escape (should be null): {pal2}")
        # skip link becomes visible on focus and lands in viewport
        page.evaluate("() => document.querySelector('.skip-link')?.focus()")
        page.wait_for_timeout(600)
        skip = page.evaluate("""() => { const el=document.querySelector('.skip-link');
          const r=el.getBoundingClientRect();
          return {y:Math.round(r.y), h:Math.round(r.height),
                  focused:document.activeElement===el}; }""")
        print(f"    skip link focused: {skip}")
        check("skip link visible in viewport when focused",
              skip["focused"] and skip["y"] >= 0, str(skip))
        # composer + chat chrome targets at 360 (touch)
        page.set_viewport_size({"width": 360, "height": 740})
        show(page, "home", 800)
        page.evaluate("() => document.querySelector('#mobileNewChat')?.click()")
        page.wait_for_timeout(900)
        # go to chat surface: click New chat in sidebar drawer is fiddly;
        # audit whatever chrome is visible at 360 on home + composer if present
        m360 = page.evaluate(AUDIT)
        print(f"[home-360] overflow={m360['overflow']} small={m360['smallCount']} "
              f"{m360['small'][:8]} lowPh={m360['lowPh'][:3]}")
        composer = page.evaluate("""() => [...document.querySelectorAll(
            '.composer button, .composer [role="button"], .mobile-topbar button')]
          .filter(el=>el.checkVisibility() && !el.closest('.model-dropdown'))
          .map(el=>{const r=el.getBoundingClientRect();
            const a=getComputedStyle(el,'::after');
            const halo=(a.content!=='none' && a.position==='absolute')
              ? Math.abs(parseFloat(a.top)||0)+Math.abs(parseFloat(a.bottom)||0) : 0;
            return (el.getAttribute('aria-label')||el.title||el.innerText||'').trim()
              .slice(0,32)+' '+Math.round(r.width)+'x'
              +Math.round(r.height+halo);})""")
        print(f"    composer/topbar controls at 360 (hit height incl. halo): {composer}")
        small_composer = [c for c in composer
                          if int(c.rsplit('x', 1)[1]) < 44]
        print(f"    (mouse context, coarse rules off: {small_composer})")
        check("no placeholder below AA contrast (home 360)",
              not m360["lowPh"], str(m360["lowPh"][:3]))
        page.set_viewport_size({"width": 1280, "height": 900})
        # label-in-name: visible words must be inside the accessible name
        show(page, "settings", 1500)
        lin = page.evaluate("""() => [...document.querySelectorAll(
            'button,a[href],[role="button"],[role="tab"]')]
          .filter(el=>el.checkVisibility() && el.getAttribute('aria-label'))
          .map(el=>({vis:(el.innerText||'').trim().replace(/\\s+/g,' '),
                     name:el.getAttribute('aria-label')}))
          .filter(x=>x.vis.length>2 && !x.name.toLowerCase()
            .includes(x.vis.toLowerCase().slice(0,24)))
          .slice(0,10)""")
        print(f"    label-in-name mismatches (settings): {lin}")
        # text-spacing resilience (WCAG 1.4.12) at 360 on home
        page.set_viewport_size({"width": 360, "height": 740})
        show(page, "home", 1200)
        page.add_style_tag(content="""* { letter-spacing:.12em !important;
          word-spacing:.16em !important; line-height:1.5 !important; }
          p { margin-bottom:2em !important; }""")
        page.wait_for_timeout(500)
        ts = page.evaluate("""() => ({overflow:
            document.documentElement.scrollWidth-innerWidth,
          clipped:[...document.querySelectorAll('button')]
            .filter(el=>el.checkVisibility() && el.scrollWidth>el.clientWidth+3
              && getComputedStyle(el).overflowX==='hidden')
            .map(el=>(el.innerText||'').trim().slice(0,30)).slice(0,6)})""")
        print(f"    text-spacing home-360: {ts}")
        check("text-spacing: no page overflow at 360", ts["overflow"] <= 1, str(ts))
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        page.set_viewport_size({"width": 1280, "height": 900})
        # palette focus trap: Tab stays inside, Escape returns focus
        page.evaluate("() => document.querySelector('#newChatBtn')?.focus()")
        page.keyboard.press("Control+p")
        page.wait_for_timeout(900)
        pal_open = page.evaluate("""() => { const d=[...document.querySelectorAll(
            '[role="dialog"],.palette,.command-palette')]
            .find(el=>el.checkVisibility());
          return {open:!!d, focusIn:!!(d && d.contains(document.activeElement)),
            focus:(document.activeElement?.placeholder
              ||document.activeElement?.getAttribute?.('aria-label')||'')}; }""")
        print(f"    palette open: {pal_open}")
        for _ in range(6):
            page.keyboard.press("Tab")
            page.wait_for_timeout(80)
        pal_tab = page.evaluate("""() => { const d=[...document.querySelectorAll(
            '[role="dialog"],.palette,.command-palette')]
            .find(el=>el.checkVisibility());
          return {stillOpen:!!d, focusIn:!!(d && d.contains(document.activeElement)),
            focus:(document.activeElement?.placeholder
              ||document.activeElement?.getAttribute?.('aria-label')
              ||document.activeElement?.innerText||'').toString().slice(0,40)}; }""")
        print(f"    palette after 6 Tabs: {pal_tab}")
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        pal_after = page.evaluate("""() => ({focus:document.activeElement?.id
            ||document.activeElement?.tagName,
          name:(document.activeElement?.getAttribute?.('aria-label')
            ||document.activeElement?.innerText||'').trim().slice(0,40)})""")
        print(f"    palette after Escape: {pal_after}")
        if pal_open["open"]:
            check("palette traps Tab focus", pal_tab["focusIn"], str(pal_tab))
        # ---- reduced motion ----
        ctx2 = browser.new_context(viewport={"width": 390, "height": 844},
                                   has_touch=True, is_mobile=True,
                                   reduced_motion="reduce",
                                   service_workers="block")
        ctx2.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        p2 = ctx2.new_page()
        p2.goto(furl, wait_until="domcontentloaded", timeout=60000)
        p2.wait_for_timeout(1000)
        p2.get_by_role("button", name="Begin").click()
        p2.wait_for_timeout(400)
        p2.locator("#authUsername").fill("fix7uiux")
        p2.locator("#authPassword").fill("Probe-Test-Password-123")
        p2.locator("#authSubmit").click()
        p2.wait_for_timeout(2800)
        motion = p2.evaluate("""() => { let anim=0, trans=0, worst=[];
          for(const el of document.querySelectorAll('body *')){
            if(!el.checkVisibility()) continue;
            const s=getComputedStyle(el);
            const ad=parseFloat(s.animationDuration)||0;
            const td=parseFloat(s.transitionDuration)||0;
            if(ad>0.01){anim++; worst.push('anim '+(el.className||el.tagName).toString().slice(0,30)+' '+s.animationDuration);}
            if(td>0.01){trans++; if(worst.length<8) worst.push('trans '+(el.className||el.tagName).toString().slice(0,30)+' '+s.transitionDuration);}
          }
          return {anim, trans, worst:worst.slice(0,8),
                  scroll:getComputedStyle(document.documentElement).scrollBehavior}; }""")
        print(f"    reduced-motion: {motion}")
        touch_composer = p2.evaluate("""() => [...document.querySelectorAll(
            '.composer button, .mobile-topbar button')]
          .filter(el=>el.checkVisibility() && !el.closest('.model-dropdown'))
          .map(el=>{const r=el.getBoundingClientRect();
            const a=getComputedStyle(el,'::after');
            const halo=(a.content!=='none' && a.position==='absolute')
              ? Math.abs(parseFloat(a.top)||0)+Math.abs(parseFloat(a.bottom)||0) : 0;
            return (el.getAttribute('aria-label')||el.title||el.innerText||'').trim()
              .slice(0,32)+' '+Math.round(r.width)+'x'
              +Math.round(r.height+halo);})""")
        print(f"    touch composer/topbar at 390: {touch_composer}")
        small_touch = [c for c in touch_composer
                       if int(c.rsplit('x', 1)[1]) < 44]
        check("composer/topbar touch targets >=44px hit height (coarse)",
              not small_touch, str(small_touch))
        check("reduced motion: no long animations/transitions",
              motion["anim"] == 0 and motion["trans"] == 0, str(motion))
        ctx2.close()
        main_ctx.close()
        browser.close()
    bad = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} checks pass; fails={bad}")


def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix7u-") as tmp:
        snap = Path(tmp)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend", "mainfiles/backend"], cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new if p.endswith((".py", ".js", ".css", ".html")))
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
        Path("/dev/shm/f7u").mkdir(parents=True, exist_ok=True)
        log = Path("/dev/shm/f7u/backend.log").open("w")  # noqa: SIM115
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
