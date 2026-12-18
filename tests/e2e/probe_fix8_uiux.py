"""FIX8-UIUX probe: new angles vs fix2-7 (contrast/overflow>=360 done).

320px all 36 screens, CLS per screen open, tiny text, truncated-no-title,
duplicate accessible names, hover-only controls, scrollable regions not
keyboard focusable, input semantics, colour-only dots, switch/slider/
progress semantics, prose link underlines, filled long-title chats, menu
keyboard journeys, confirm dialog, error+slow API states, forced-colors,
text-only 200% zoom, document title per tab.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix8_uiux.py
     F8U_FEATS=home,settings  F8U_ONLY=sweep,menus,error,filled,forced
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
CLS_INIT = """
window.__cls = 0; window.__clsN = 0;
try { new PerformanceObserver(list => {
  for (const e of list.getEntries()) {
    if (!e.hadRecentInput) { window.__cls += e.value; window.__clsN++; }
  }}).observe({type:'layout-shift', buffered:true}); } catch(e) {}
"""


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
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]')
      && !el.classList.contains('sr-only') && !el.closest('.sr-only'); }
    catch(e){ return false; } };
  const name = el => (el.getAttribute('aria-label')||el.innerText||el.value
    ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,45);
  const tiny=[]; const seenTiny=new Set();
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el) || el.closest('svg')) continue;
    const direct=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1);
    if(!direct) continue;
    const fs=parseFloat(getComputedStyle(el).fontSize);
    if(fs<11){ const k=Math.round(fs*10)+' '+(el.className||'').toString().slice(0,30);
      if(!seenTiny.has(k)){seenTiny.add(k);
        tiny.push(fs+'px "'+(el.innerText||'').trim().slice(0,28)+'" '+(el.className||'').toString().slice(0,32));} } }
  const trunc=[];
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)) continue;
    const s=getComputedStyle(el);
    const clippedX = el.scrollWidth>el.clientWidth+4 && ['hidden','clip'].includes(s.overflowX);
    const clamp = s.webkitLineClamp && s.webkitLineClamp!=='none'
      && el.scrollHeight>el.clientHeight+4;
    if((clippedX||clamp) && (el.innerText||'').trim().length>3
       && !el.title && !el.getAttribute('aria-label')
       && !el.closest('[title]') && el.children.length<3 && !el.classList.contains('sg-dup-title'))
      trunc.push('"'+(el.innerText||'').trim().slice(0,34)+'" '+(el.className||'').toString().slice(0,30)); }
  const counts={};
  for(const el of document.querySelectorAll('button,a[href],[role="button"]')){
    if(!vis(el) || parseFloat(getComputedStyle(el).opacity)<0.05) continue;
    const n=name(el).toLowerCase(); if(n.length<2) continue;
    counts[n]=(counts[n]||0)+1; }
  const dupNames=Object.entries(counts).filter(([,c])=>c>2).map(([n,c])=>n+' x'+c);
  const hoverOnly=[];
  for(const el of document.querySelectorAll('button,a[href],[role="button"],input,select')){
    if(!vis(el)) continue;
    let op=1, node=el;
    while(node && node!==document.body){ op*=parseFloat(getComputedStyle(node).opacity); node=node.parentElement; }
    if(op<0.05 && el.tabIndex>=0 && !el.disabled && !el.closest('.switch'))
      hoverOnly.push(name(el)+' '+(el.className||'').toString().slice(0,30)); }
  const scrollNoFocus=[];
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)) continue;
    const s=getComputedStyle(el);
    const canY=['auto','scroll'].includes(s.overflowY)&&el.scrollHeight>el.clientHeight+8;
    const canX=['auto','scroll'].includes(s.overflowX)&&el.scrollWidth>el.clientWidth+8;
    if((canY||canX) && el.tabIndex<0 && el.tagName!=='TEXTAREA' && el.tagName!=='SELECT' && el.getAttribute('role')!=='tablist' && !el.classList.contains('tab-list') && !el.classList.contains('poster-stage-scroll'))
      scrollNoFocus.push((canX?'x':'y')+' '+(el.className||el.tagName).toString().slice(0,36)
        +' label='+el.getAttribute('aria-label')); }
  const inputs=[];
  for(const el of document.querySelectorAll('input,textarea')){
    if(!vis(el)||['hidden','checkbox','radio','file','color','range','submit','button'].includes(el.type)) continue;
    const hint=((el.placeholder||'')+' '+(el.getAttribute('aria-label')||'')
      +' '+(el.name||'')+' '+(el.id||'')).toLowerCase();
    const flags=[];
    if(/search|filter|find/.test(hint)&&el.type==='text') flags.push('search-as-text');
    if(/e-?mail/.test(hint)&&el.type==='text') flags.push('email-as-text');
    if(/\burl\b|website|endpoint|server address/.test(hint)&&el.type==='text') flags.push('url-as-text');
    if(/api key|token|secret|password/.test(hint)&&el.type==='text'&&!el.readOnly) flags.push('secret-as-text');
    if(/(port|count|number|amount|budget|limit|days|hours|minutes|seconds|width|height|seed|steps|temperature|price|cost)/.test(hint)
       &&el.type==='text'&&!el.inputMode) flags.push('number-as-text');
    if(/(api key|token|secret|username|url|endpoint|model id|code|command|path|folder)/.test(hint)
       && !['none','off'].includes(el.autocapitalize) && el.type!=='password') flags.push('autocap-on');
    if(/(api key|token|secret|code|command|model id|url|path)/.test(hint)
       && el.spellcheck!==false) flags.push('spellcheck-on');
    if(flags.length) inputs.push(hint.trim().slice(0,40)+' ['+flags.join(',')+']'); }
  const dots=[];
  for(const el of document.querySelectorAll('span,div,i')){
    if(!vis(el)) continue;
    const r=el.getBoundingClientRect(), cls=(el.className||'').toString();
    if(r.width>=6&&r.width<=14&&r.height>=6&&r.height<=14
       &&/(dot|status|indicator|presence|health)/i.test(cls)
       &&!(el.innerText||'').trim()&&!el.getAttribute('aria-label')&&!el.title
       &&!el.closest('[aria-label],[title]'))
      dots.push(cls.slice(0,40)); }
  const sem=[];
  for(const el of document.querySelectorAll('[role="switch"]'))
    if(vis(el)&&!el.hasAttribute('aria-checked')) sem.push('switch-no-checked '+name(el));
  for(const el of document.querySelectorAll('input[type="range"]'))
    if(vis(el)&&!el.getAttribute('aria-label')&&!el.closest('label')
       &&!(el.id&&document.querySelector('label[for="'+CSS.escape(el.id)+'"]')))
      sem.push('range-unlabelled '+(el.id||el.className));
  for(const el of document.querySelectorAll('[role="progressbar"],progress'))
    if(vis(el)&&!el.getAttribute('aria-label')&&!el.getAttribute('aria-labelledby'))
      sem.push('progress-unlabelled '+(el.className||'').toString().slice(0,30));
  for(const el of document.querySelectorAll('[role="tab"]'))
    if(vis(el)&&!el.hasAttribute('aria-selected')) sem.push('tab-no-selected '+name(el));
  for(const el of document.querySelectorAll('[aria-expanded="true"]'))
    if(vis(el)){ const ctl=el.getAttribute('aria-controls');
      if(ctl&&!document.getElementById(ctl)) sem.push('expanded-controls-missing '+name(el)); }
  const links=[];
  for(const el of document.querySelectorAll('p a[href],li a[href],td a[href]')){
    if(!vis(el)) continue;
    const s=getComputedStyle(el);
    if(!s.textDecorationLine.includes('underline')
       && s.borderBottomWidth==='0px' && !el.querySelector('i,svg,img'))
      links.push((el.innerText||'').trim().slice(0,32)); }
  const clipped=[];
  for(const el of document.querySelectorAll('button,[role="tab"]')){
    if(!vis(el)) continue;
    if(el.scrollWidth>el.clientWidth+3&&getComputedStyle(el).overflowX==='hidden'
       &&(el.innerText||'').trim()) clipped.push(name(el)); }
  const small=[];
  for(const el of document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')){
    if(!vis(el)) continue;
    if(['checkbox','radio','range','hidden','file'].includes(el.type)) continue;
    if(el.tagName==='A'&&el.closest('p,li,td')) continue;
    if(parseFloat(getComputedStyle(el).opacity)<0.05) continue;
    const r=el.getBoundingClientRect();
    let halo=0; const a=getComputedStyle(el,'::after');
    if(a.content!=='none'&&a.position==='absolute')
      halo=Math.abs(parseFloat(a.top)||0)+Math.abs(parseFloat(a.bottom)||0);
    if(r.height+halo<44||r.width<24)
      small.push((name(el)||el.tagName)+' '+Math.round(r.width)+'x'+Math.round(r.height+halo)); }
  return {overflow:document.documentElement.scrollWidth-innerWidth,
    title:document.title, tiny:tiny.slice(0,6), trunc:[...new Set(trunc)].slice(0,6),
    truncN:new Set(trunc).size, dupNames:dupNames.slice(0,6),
    hoverOnly:[...new Set(hoverOnly)].slice(0,8), hoverN:new Set(hoverOnly).size,
    scrollNoFocus:[...new Set(scrollNoFocus)].slice(0,6),
    inputs:[...new Set(inputs)].slice(0,8), dots:[...new Set(dots)].slice(0,5),
    sem:sem.slice(0,6), links:[...new Set(links)].slice(0,5),
    clipped:[...new Set(clipped)].slice(0,6),
    small:small.slice(0,8), smallN:small.length};
}"""


def show(page, feat, wait=1300):
    page.evaluate("window.__cls=0; window.__clsN=0;")
    page.evaluate(
        f"async () => {{ const m=await import('/js/features/tabs/tabs.js');"
        f" m.showTool({json.dumps(feat)}); }}")
    page.wait_for_timeout(wait)
    return page.evaluate("() => ({cls:Math.round(window.__cls*1000)/1000, n:window.__clsN})")


def report(tag, m, cls=None):
    flags = []
    if m["overflow"] > 1:
        flags.append(f"OVERFLOW {m['overflow']}")
    if m["tiny"]:
        flags.append(f"TINY {m['tiny']}")
    if m["truncN"]:
        flags.append(f"TRUNC-NO-TITLE x{m['truncN']} {m['trunc']}")
    if m["dupNames"]:
        flags.append(f"DUP-NAMES {m['dupNames']}")
    if m["hoverN"]:
        flags.append(f"HOVER-ONLY x{m['hoverN']} {m['hoverOnly']}")
    if m["scrollNoFocus"]:
        flags.append(f"SCROLL-NO-FOCUS {m['scrollNoFocus']}")
    if m["inputs"]:
        flags.append(f"INPUT-SEMANTICS {m['inputs']}")
    if m["dots"]:
        flags.append(f"COLOUR-ONLY-DOT {m['dots']}")
    if m["sem"]:
        flags.append(f"SEMANTICS {m['sem']}")
    if m["links"]:
        flags.append(f"LINK-NO-UNDERLINE {m['links']}")
    if m["clipped"]:
        flags.append(f"CLIPPED {m['clipped']}")
    if cls and cls["cls"] > 0.1:
        flags.append(f"CLS {cls}")
    print(f"[{tag}] title={m['title']!r} small={m['smallN']} {m['small'][:4]}"
          + (f" cls={cls['cls']}({cls['n']})" if cls else ""))
    for f in flags:
        print(f"    !! {f}")
    return flags


def login_ui(page, furl, user):
    page.goto(furl, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Begin").click()
    page.wait_for_timeout(400)
    page.locator("#authUsername").fill(user)
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    page.wait_for_timeout(2800)


def focus_info(page):
    return page.evaluate("""() => { const el=document.activeElement;
      if(!el||el===document.body) return {body:true};
      return {tag:el.tagName, id:el.id||'',
        name:(el.getAttribute('aria-label')||el.innerText||el.placeholder||'')
          .trim().replace(/\\s+/g,' ').slice(0,44),
        role:el.getAttribute('role')||''}; }""")


def run(furl, burl):  # noqa: PLR0912, PLR0915
    api(burl, "/api/auth/register",
        {"username": "fix8uiux", "password": "Probe-Test-Password-123"})
    _, tok = api(burl, "/api/auth/login",
                 {"username": "fix8uiux", "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token") or ""
    print(f"token={'yes' if token else 'NO'} keys={list(tok)[:6]}")
    feats = (os.environ.get("F8U_FEATS", "").split(",")
             if os.environ.get("F8U_FEATS") else FEATURES)
    only = os.environ.get("F8U_ONLY", "")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def new_ctx(w, h, touch=False, **kw):
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=touch, is_mobile=touch,
                                      service_workers="block", **kw)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(CLS_INIT)
            return ctx

        if not only or "sweep" in only:
            ctx = new_ctx(320, 640, touch=True)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:140]))
            login_ui(page, furl, "fix8uiux")
            print(f"boot cls={page.evaluate('() => window.__cls')} errs={errs[:3]}")
            worst = (0, "")
            for feat in feats:
                cls = show(page, feat)
                if cls["cls"] > worst[0]:
                    worst = (cls["cls"], feat)
                report(f"320 {feat}", page.evaluate(AUDIT), cls)
            print(f"WORST CLS 320: {worst}")
            check("320: no screen CLS > 0.1 on open", worst[0] <= 0.1, str(worst))
            page.set_viewport_size({"width": 1280, "height": 900})
            worst = (0, "")
            titles = {}
            for feat in feats:
                cls = show(page, feat, 1100)
                if cls["cls"] > worst[0]:
                    worst = (cls["cls"], feat)
                m = page.evaluate(AUDIT)
                titles[feat] = m["title"]
                report(f"1280 {feat}", m, cls)
            print(f"WORST CLS 1280: {worst}")
            print(f"titles distinct={len(set(titles.values()))}/{len(titles)} "
                  f"{list(titles.items())[:5]}")
            check("1280: no screen CLS > 0.1 on open", worst[0] <= 0.1, str(worst))
            for feat in ["home", "settings", "work.email",
                         "create.documents", "library.skills"]:
                show(page, feat, 900)
                page.evaluate("() => document.documentElement.style.fontSize='200%'")
                page.wait_for_timeout(500)
                m = page.evaluate(AUDIT)
                print(f"[text200 {feat}] overflow={m['overflow']} "
                      f"clipped={m['clipped']} small={m['smallN']}")
                page.evaluate("() => document.documentElement.style.fontSize=''")
            ctx.close()

        if not only or "filled" in only:
            long_title = ("Quarterly planning discussion about the very long "
                          "project name Supercalifragilisticexpialidocious-"
                          "unbrokenwordthatkeepsgoingandgoingandgoing 2026")
            made = 0
            for i in range(14):
                st, body = api(burl, "/api/chats",
                            {"title": f"{i} {long_title}", "model": "mock::smoke-test"}, token)
                if i == 0:
                    print(f"seed first status={st} body={str(body)[:200]}")
                if st in (200, 201):
                    made += 1
            print(f"seeded chats={made}")
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            login_ui(page, furl, "fix8uiux")
            page.wait_for_timeout(1200)
            report("filled-chats 360", page.evaluate(AUDIT))
            side = page.evaluate("""() => [...document.querySelectorAll('.chat-item')]
              .filter(el=>el.checkVisibility()).slice(0,5).map(el=>({
                text:(el.innerText||'').trim().slice(0,50),
                title:el.title||el.querySelector('[title]')?.title||'',
                h:Math.round(el.getBoundingClientRect().height),
                actions:[...el.querySelectorAll('button')].map(b=>({
                  n:b.getAttribute('aria-label')||b.title||'',
                  op:getComputedStyle(b).opacity,
                  w:Math.round(b.getBoundingClientRect().width),
                  h:Math.round(b.getBoundingClientRect().height)}))}))""")
            print(f"    sidebar items: {json.dumps(side)[:1000]}")
            page.set_viewport_size({"width": 1280, "height": 900})
            page.wait_for_timeout(800)
            report("filled-chats 1280", page.evaluate(AUDIT))
            ctx.close()

        if not only or "menus" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            login_ui(page, furl, "fix8uiux")
            show(page, "home", 1200)
            popups = page.evaluate("""() => [...document.querySelectorAll('[aria-haspopup]')]
              .filter(el=>el.checkVisibility()).map(el=>({
                name:(el.getAttribute('aria-label')||el.innerText||'').trim().slice(0,36),
                popup:el.getAttribute('aria-haspopup'), id:el.id,
                cls:(el.className||'').toString().slice(0,36)}))""")
            print(f"    haspopup controls home: {popups}")
            diag = page.evaluate("""() => { const el=document.getElementById('chatHistoryFilters');
              const r=el?.getBoundingClientRect();
              return el?{disabled:el.disabled, tabIndex:el.tabIndex,
                inert:!!el.closest('[inert]'), hidden:!!el.closest('.hidden'),
                rect:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)],
                vis:el.checkVisibility()}:null; }""")
            print(f"    filters diag: {diag}")
            show(page, "settings", 1100)
            skip = page.evaluate("""() => { const el=document.querySelector('.skip-link');
              return {href:el?.getAttribute('href'), text:el?.innerText,
                inert:el?.hasAttribute('inert'),
                targetVis:document.querySelector('#messages')?.checkVisibility()}; }""")
            print(f"    skip link on settings: {skip}")
            page.evaluate("() => document.querySelector('.skip-link')?.focus()")
            page.keyboard.press("Enter")
            page.wait_for_timeout(500)
            print(f"    after skip Enter on settings focus: {focus_info(page)}")
            check("skip link targets visible pane on tool screens",
                  skip["href"] == "#toolViewTitle"
                  and focus_info(page).get("id") == "toolViewTitle", str(skip))
            show(page, "work.calendar", 3000)
            colour = page.evaluate("""() => [...document.querySelectorAll('input[type=color]')]
              .filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect();
                return (el.getAttribute('aria-label')||'')+' '+Math.round(r.width)+'x'+Math.round(r.height);})""")
            print(f"    colour inputs 1280: {colour}")
            check("colour input >=44px wide on desktop",
                  bool(colour) and all(int(c.rsplit('x',1)[0].rsplit(' ',1)[1])>=44 for c in colour), str(colour))
            show(page, "home", 1100)
            for i, p in enumerate(popups[:7]):
                page.evaluate(f"""() => {{ const els=[...document.querySelectorAll('[aria-haspopup]')]
                  .filter(el=>el.checkVisibility()); els[{i}]?.focus(); }}""")
                before = focus_info(page)
                page.keyboard.press("Enter")
                page.wait_for_timeout(600)
                opened = page.evaluate("""() => [...document.querySelectorAll(
                    '[role="menu"],[role="listbox"],[role="dialog"]')]
                  .filter(el=>el.checkVisibility()).map(el=>({
                    role:el.getAttribute('role'), label:el.getAttribute('aria-label')||'',
                    items:el.querySelectorAll('[role="menuitem"],[role="option"],button').length,
                    focusIn:el.contains(document.activeElement)}))""")
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(250)
                after_arrow = focus_info(page)
                page.keyboard.press("Escape")
                page.wait_for_timeout(400)
                after_esc = focus_info(page)
                still = page.evaluate("""() => [...document.querySelectorAll(
                    '[role="menu"],[role="listbox"]')].filter(el=>el.checkVisibility()).length""")
                print(f"    popup[{i}] {p['name']!r}: before={before} opened={opened} "
                      f"arrow->{after_arrow} esc->{after_esc} stillOpen={still}")
            page.evaluate("""async () => { const m=await import('/js/shared/confirm.js');
              window.__confirm=m.showConfirmDialog({title:'Delete this chat?',
                message:'It will be permanently removed.'}); }""")
            page.wait_for_timeout(600)
            dlg = page.evaluate("""() => { const d=document.querySelector('[role="alertdialog"]');
              return d?{label:d.getAttribute('aria-labelledby'),
                describedby:d.getAttribute('aria-describedby'),
                focus:(document.activeElement?.innerText||'').trim(),
                modal:d.getAttribute('aria-modal')}:null; }""")
            print(f"    confirm dialog: {dlg}")
            check("confirm dialog message is aria-describedby",
                  bool(dlg and dlg["describedby"]), str(dlg))
            for _ in range(4):
                page.keyboard.press("Tab")
                page.wait_for_timeout(120)
            print(f"    confirm after 4 Tabs focus: {focus_info(page)}")
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            still = page.evaluate('() => !!document.querySelector("[role=alertdialog]")')
            print(f"    confirm after Escape: open={still} focus={focus_info(page)}")
            ctx.close()

        if not only or "error" in only:
            for mode in ["500", "abort", "slow"]:
                ctx = new_ctx(390, 844, touch=True)
                page = ctx.new_page()
                login_ui(page, furl, "fix8uiux")
                if mode == "500":
                    page.route("**/api/**", lambda r: r.fulfill(
                        status=500, content_type="application/json",
                        body='{"detail":"Internal Server Error"}')
                        if "/auth/" not in r.request.url else r.continue_())
                elif mode == "abort":
                    page.route("**/api/**", lambda r: r.abort()
                        if "/auth/" not in r.request.url else r.continue_())
                else:
                    def slow(r):
                        if "/auth/" in r.request.url:
                            r.continue_()
                        else:
                            time.sleep(4)
                            with suppress(Exception):
                                r.continue_()
                    page.route("**/api/**", slow)
                for feat in ["work.agents", "knowledge.files", "library.skills",
                             "work.email", "create.documents"]:
                    show(page, feat, 2600 if mode == "slow" else 1800)
                    txt = page.evaluate("""() => { const main=document.querySelector(
                        'main,[role="main"]')||document.body;
                      const vis=[...main.querySelectorAll('h1,h2,h3,p,button,[role="alert"],[role="status"]')]
                        .filter(el=>el.checkVisibility()&&(el.innerText||'').trim())
                        .map(el=>(el.innerText||'').trim().replace(/\\s+/g,' ').slice(0,70));
                      return [...new Set(vis)].slice(0,14); }""")
                    busy = page.evaluate("""() => ({busy:document.querySelectorAll('[aria-busy="true"]').length,
                      spinners:[...document.querySelectorAll('[class*="spinner"],[class*="loading"],[class*="skeleton"]')]
                        .filter(el=>el.checkVisibility()).length,
                      toasts:[...document.querySelectorAll('[data-test-id="toast"]')]
                        .map(el=>(el.innerText||'').trim().slice(0,60))})""")
                    scan = page.evaluate("""() => { const t=(document.querySelector(
                        '#toolViewBody')?.innerText||'').replace(/\\s+/g,' ');
                      const hits=[...t.matchAll(/[^.]{0,60}(could not|can't reach|cannot|failed|try again|loading|no [a-z]+ yet|nothing here)[^.]{0,60}/gi)]
                        .map(m=>m[0].trim()).slice(0,6);
                      return {len:t.length, hits}; }""")
                    print(f"[{mode} {feat}] busy={busy} scan={scan}")
                    print(f"    text: {txt}")
                    if feat == "work.email" and mode in ("500", "abort"):
                        check(f"email {mode}: drafts not stuck loading",
                              not any("Loading drafts" in h for h in scan["hits"]),
                              str(scan["hits"]))
                ctx.close()

        if not only or "forced" in only:
            ctx = new_ctx(1280, 900, forced_colors="active")
            page = ctx.new_page()
            login_ui(page, furl, "fix8uiux")
            for feat in ["home", "settings"]:
                show(page, feat, 1100)
                fc = page.evaluate("""() => { const btns=[...document.querySelectorAll('button')]
                    .filter(el=>el.checkVisibility()).slice(0,60);
                  const noBorder=btns.filter(el=>{const s=getComputedStyle(el);
                    return s.borderTopWidth==='0px'&&s.outlineWidth==='0px';}).length;
                  return {buttons:btns.length, noBorderOrOutline:noBorder,
                    bodyBg:getComputedStyle(document.body).backgroundColor}; }""")
                print(f"[forced-colors {feat}] {fc}")
            ctx.close()
        browser.close()
    bad = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} checks pass; fails={bad}")


def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix8u-") as tmp:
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
        Path("/dev/shm/f8ui").mkdir(parents=True, exist_ok=True)
        log = Path("/dev/shm/f8ui/backend.log").open("w")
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
