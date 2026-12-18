"""FIX10-UI probe: new angles vs fix2-9.

ARIA integrity (duplicate ids, dangling refs, invalid roles, form-button
types, placeholder links, visible undefined/NaN/[object), accent presets
x themes, code-theme mismatch (github in dark / github-dark in light),
largest font (20px) + roomy density all screens, filled long-content
chat (wide table/code/unbroken URL), many open tabs, dialogs at 320px,
composer stress + short viewport (phone keyboard), toast stacking,
offline telling, separator/slider keyboard semantics.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix10_ui.py
     F10_FEATS=home,settings F10_ONLY=sweep,aria,accent,bigfont,filled,tabs,dialogs,stress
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
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base  # noqa: E402
import probe_fix9_ui as fix9  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FEATURES = base.FEATURES
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


ARIA = r"""() => {
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]')
      && !el.classList.contains('sr-only') && !el.closest('.sr-only'); }
    catch(e){ return false; } };
  const nm = el => (el.getAttribute('aria-label')||el.innerText||el.id
    ||el.tagName).trim().replace(/\s+/g,' ').slice(0,40);
  // duplicate ids (whole document + visible subset)
  const ids = {}; const dupAll=[], dupVis=[];
  for(const el of document.querySelectorAll('[id]')){
    (ids[el.id] = ids[el.id]||[]).push(el); }
  for(const [id,els] of Object.entries(ids)) if(els.length>1){
    dupAll.push(id+'x'+els.length);
    if(els.filter(vis).length>1) dupVis.push(id+'x'+els.filter(vis).length); }
  // dangling ARIA references on visible elements
  const dangling=[];
  for(const el of document.querySelectorAll(
      '[aria-labelledby],[aria-describedby],[aria-controls],[aria-owns],[aria-activedescendant]')){
    if(!vis(el)) continue;
    for(const attr of ['aria-labelledby','aria-describedby','aria-controls','aria-owns']){
      const v=el.getAttribute(attr); if(!v) continue;
      for(const ref of v.split(/\s+/)) if(ref && !document.getElementById(ref))
        dangling.push(nm(el)+' '+attr+'->'+ref); }
    const ad=el.getAttribute('aria-activedescendant');
    if(ad && !document.getElementById(ad)) dangling.push(nm(el)+' activedescendant->'+ad); }
  // invalid / suspicious roles
  const ROLES=new Set(('alert alertdialog application article banner button cell checkbox '+
    'columnheader combobox complementary contentinfo definition deletion dialog directory '+
    'document feed figure form grid gridcell group heading img insertion link list listbox '+
    'listitem log main marquee math menu menubar menuitem menuitemcheckbox menuitemradio '+
    'navigation none note option presentation progressbar radio radiogroup region row '+
    'rowgroup rowheader scrollbar search searchbox separator slider spinbutton status '+
    'switch tab table tablist tabpanel term textbox timer toolbar tooltip tree treegrid '+
    'treeitem').split(' '));
  const badRoles=[];
  for(const el of document.querySelectorAll('[role]')){
    if(!vis(el)) continue;
    for(const r of el.getAttribute('role').split(/\s+/))
      if(r && !ROLES.has(r)) badRoles.push(nm(el)+' role='+r); }
  // aria-expanded without popup/controls context, aria-checked misuse
  const expNoCtl=[];
  for(const el of document.querySelectorAll('[aria-expanded]')){
    if(!vis(el)) continue;
    if(!el.getAttribute('aria-controls') && !el.getAttribute('aria-haspopup')
       && !el.closest('details') && el.tagName!=='SUMMARY')
      expNoCtl.push(nm(el)); }
  // buttons inside forms without type (accidental submit)
  const formBtns=[];
  for(const b of document.querySelectorAll('form button')){
    if(vis(b) && !b.getAttribute('type')) formBtns.push(nm(b)); }
  // placeholder / javascript links
  const badLinks=[];
  for(const a of document.querySelectorAll('a[href]')){
    if(!vis(a)) continue;
    const h=a.getAttribute('href');
    if(h==='#' || h.toLowerCase().startsWith('javascript:')) badLinks.push(nm(a)+' '+h); }
  // visible junk text
  const junk=[];
  const bodyText=(document.body.innerText||'');
  for(const pat of ['[object Object]','undefined','NaN','[object'])
    if(bodyText.includes(pat)) junk.push(pat);
  // disabled controls still focusable / aria-disabled focusable without tabindex mgmt
  const disFocus=[];
  for(const el of document.querySelectorAll('button,input,select,textarea,a[href]')){
    if(!vis(el)) continue;
    if(el.disabled && el.tabIndex>=0) disFocus.push(nm(el)); }
  // images without alt attribute at all
  const imgNoAlt=[...document.querySelectorAll('img')].filter(
    i=>vis(i)&&!i.hasAttribute('alt')).length;
  // required fields not marked
  const reqNoMark=[];
  for(const el of document.querySelectorAll('input[required],select[required],textarea[required]')){
    if(!vis(el) || el.disabled) continue;
    const lab=(el.id&&document.querySelector('label[for="'+el.id+'"]'))
      ||el.closest('label');
    const txt=(lab?lab.innerText:'')+(el.getAttribute('aria-label')||'');
    if(!/[*]|required/i.test(txt) && el.getAttribute('aria-required')!=='true')
      reqNoMark.push(nm(el)); }
  return {dupAll:dupAll.slice(0,8), dupVis:dupVis.slice(0,8),
    dangling:[...new Set(dangling)].slice(0,8), danglingN:new Set(dangling).size,
    badRoles:[...new Set(badRoles)].slice(0,6), expNoCtl:[...new Set(expNoCtl)].slice(0,6),
    formBtns:[...new Set(formBtns)].slice(0,6), badLinks:badLinks.slice(0,6),
    junk, disFocus:disFocus.slice(0,6), imgNoAlt, reqNoMark:reqNoMark.slice(0,6)};
}"""

CONTRAST_LEAF = r"""() => {
  // worst visible text-leaf contrast (composited bg), like fix7 but compact
  const parse=c=>{const m=c.match(/[\d.]+/g).map(Number);
    if(c.startsWith('color(srgb')) return {r:m[0]*255,g:m[1]*255,b:m[2]*255,
      a:m.length>3?m[3]:1};
    return {r:m[0],g:m[1],b:m[2],a:m.length>3?m[3]:1};};
  const lum=({r,g,b})=>{const f=v=>{v/=255;
    return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
    return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
  const over=(fg,bg)=>({r:fg.r*fg.a+bg.r*(1-fg.a),g:fg.g*fg.a+bg.g*(1-fg.a),
    b:fg.b*fg.a+bg.b*(1-fg.a),a:1});
  const bgOf=el=>{let layers=[],n=el;
    while(n&&n!==document.documentElement){const c=parse(getComputedStyle(n).backgroundColor);
      if(c.a>0)layers.push(c); if(c.a>=1)break; n=n.parentElement;}
    let bg={r:255,g:255,b:255,a:1};
    for(const l of layers.reverse()) bg=over(l,bg);
    return bg;};
  const vis=el=>{try{const r=el.getBoundingClientRect();
    return el.checkVisibility({checkVisibilityCSS:true})&&r.width>0&&r.height>0
      &&!el.closest('[aria-hidden="true"],[inert],.sr-only');}catch(e){return false;}};
  let worst=[];
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)||el.closest('svg,canvas'))continue;
    const direct=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1);
    if(!direct)continue;
    const s=getComputedStyle(el);
    if(parseFloat(s.opacity)<0.6)continue;
    const fg0=parse(s.color); const bg=bgOf(el);
    const fg=fg0.a<1?over(fg0,bg):fg0;
    const L1=lum(fg),L2=lum(bg);
    const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
    const fs=parseFloat(s.fontSize), bold=parseInt(s.fontWeight)>=700;
    const need=(fs>=24||(fs>=18.66&&bold))?3:4.5;
    if(ratio<need) worst.push({t:(el.innerText||'').trim().slice(0,34),
      ratio:Math.round(ratio*100)/100, need, fs,
      cls:(el.className||'').toString().slice(0,36),
      fg:s.color, bg:'rgb('+[bg.r,bg.g,bg.b].map(Math.round).join(',')+')'}); }
  worst.sort((a,b)=>a.ratio-b.ratio);
  const seen=new Set(), out=[];
  for(const w of worst){const k=w.cls+w.ratio; if(!seen.has(k)){seen.add(k);out.push(w);}}
  return out.slice(0,8);
}"""


def run(furl, burl):  # noqa: PLR0912, PLR0915
    _, reg = base.api(burl, "/api/auth/register",
                      {"username": "fix10ui", "password": "Probe-Test-Password-123"})
    token = reg.get("token") or reg.get("access_token") or ""
    if not token:
        _, reg = base.api(burl, "/api/auth/login",
                          {"username": "fix10ui", "password": "Probe-Test-Password-123"})
        token = reg.get("token") or reg.get("access_token") or ""
    print(f"token={'yes' if token else 'NO'} keys={list(reg)[:8]}")
    feats = (os.environ.get("F10_FEATS", "").split(",")
             if os.environ.get("F10_FEATS") else FEATURES)
    only = os.environ.get("F10_ONLY", "")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def new_ctx(w, h, touch=False, **kw):
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=touch, is_mobile=touch,
                                      service_workers="block", **kw)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            return ctx

        if not only or "aria" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:140]))
            base.login_ui(page, furl, "fix10ui")
            tot = {"dupVis": 0, "danglingN": 0, "badRoles": 0, "formBtns": 0,
                   "badLinks": 0, "junk": 0, "reqNoMark": 0, "expNoCtl": 0}
            for feat in feats:
                base.show(page, feat, 900)
                m = page.evaluate(ARIA)
                flags = {k: v for k, v in m.items() if v}
                for k in tot:
                    tot[k] += m[k] if isinstance(m[k], int) else len(m[k])
                if flags:
                    print(f"[aria {feat}] {json.dumps(flags)[:700]}")
            print(f"aria totals {tot} errs={errs[:3]}")
            check("aria: no visible duplicate ids", tot["dupVis"] == 0, str(tot))
            check("aria: no dangling refs", tot["danglingN"] == 0, str(tot))
            check("aria: no visible junk text", tot["junk"] == 0, str(tot))
            check("aria: expanded controls name what they control",
                  tot["expNoCtl"] == 0, str(tot))
            ctx.close()

        if not only or "accent" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix10ui")
            for theme in ["light", "dark", "oled"]:
                for accent in ["amber", "blue", "teal"]:
                    page.evaluate(
                        """([theme, accent]) => { const r=document.documentElement;
                          r.setAttribute('data-theme', theme);
                          r.setAttribute('data-accent', accent); }""",
                        [theme, accent])
                    page.wait_for_timeout(500)
                    tok = page.evaluate(
                        """() => { const r=document.documentElement;
                          const cs=getComputedStyle(r);
                          const sb=document.querySelector('#sidebar,.sidebar');
                          return {theme:r.dataset.theme, accent:r.dataset.accent,
                            bgBase:cs.getPropertyValue('--bg-base').trim(),
                            bgSurface:cs.getPropertyValue('--bg-surface').trim(),
                            text:cs.getPropertyValue('--text-primary').trim(),
                            bodyBg:getComputedStyle(document.body).backgroundColor,
                            sidebarBg:sb?getComputedStyle(sb).backgroundColor:null,
                            sidebarCls:sb?sb.className:null}; }""")
                    print(f"[tokens {theme}/{accent}] {tok}")
                    for feat in ["home", "settings"]:
                        base.show(page, feat, 800)
                        bad = page.evaluate(CONTRAST_LEAF)
                        print(f"[accent {theme}/{accent} {feat}] bad={json.dumps(bad)[:500]}")
            # code-theme mismatch: github (light) code in dark app and reverse
            for theme, code in [("dark", "github"), ("light", "github-dark"),
                                ("oled", "github")]:
                page.evaluate(
                    """([theme, code]) => { const r=document.documentElement;
                      r.setAttribute('data-theme', theme);
                      r.setAttribute('data-accent', 'amber');
                      r.setAttribute('data-code-theme', code); }""",
                    [theme, code])
                page.wait_for_timeout(400)
                toks = page.evaluate(
                    """() => { const s=getComputedStyle(document.documentElement);
                      const g=n=>s.getPropertyValue(n).trim();
                      return {codeBg:g('--code-block-bg'), kw:g('--hljs-keyword'),
                        com:g('--hljs-comment'), str:g('--hljs-string'),
                        num:g('--hljs-number'), varr:g('--hljs-variable'),
                        title:g('--hljs-title')}; }""")
                print(f"[codetheme {theme}+{code}] {toks}")
            page.evaluate(
                """() => { const r=document.documentElement;
                  r.setAttribute('data-theme','light');
                  r.removeAttribute('data-code-theme'); }""")
            ctx.close()

        if not only or "bigfont" in only:
            # largest font 20px + roomy density, phone + desktop
            for w, h, touch, tag in [(360, 740, True, "360"),
                                      (320, 640, True, "320"),
                                      (1280, 900, False, "1280")]:
                ctx = new_ctx(w, h, touch=touch)
                page = ctx.new_page()
                base.login_ui(page, furl, "fix10ui")
                page.evaluate(
                    """() => { document.documentElement.style.fontSize='20px';
                      document.body.dataset.density='roomy'; }""")
                tot_over = tot_small = 0
                for feat in feats:
                    base.show(page, feat, 800)
                    m = page.evaluate(fix9.AUDIT)
                    tot_over += m["overflow"] > 1
                    tot_small += m["smallN"]
                    if m["overflow"] > 1 or m["clipped"] or (touch and m["smallN"]):
                        print(f"[bigfont-roomy {tag} {feat}] over={m['overflow']} "
                              f"small={m['smallN']} {m['small'][:4]} clipped={m['clipped']}")
                print(f"bigfont-roomy {tag}: overflowScreens={tot_over} small={tot_small}")
                check(f"bigfont-roomy {tag}: zero overflow", tot_over == 0)
                ctx.close()

        if not only or "filled" in only:
            long_title = ("Quarterly planning Supercalifragilisticexpialidocious"
                          "unbrokenwordthatkeepsgoingandgoing 2026 review notes")
            made = []
            for i in range(16):
                st, body = base.api(burl, "/api/chats",
                                    {"title": f"{i} {long_title}",
                                     "model": "mock::smoke-test"}, token)
                if i == 0:
                    print(f"seed first status={st} body={str(body)[:220]}")
                if st in (200, 201):
                    made.append(body.get("id") or body.get("chat_id"))
            print(f"seeded chats={len(made)} first={made[:1]}")
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix10ui")
            page.wait_for_timeout(1200)
            # open first chat, inject rich assistant markdown via renderer if exposed
            rich = page.evaluate(
                """async () => {
                  const md = ['## Plan','',
                    'See https://example.com/' + 'verylongpathsegment'.repeat(12) + '?q=' + 'x'.repeat(120),
                    '', 'Word: ' + 'unbrokenword'.repeat(20), '',
                    '| Column one | Column two | Column three | Column four | Column five | Column six |',
                    '|---|---|---|---|---|---|',
                    '| alpha beta gamma | delta epsilon | zeta eta theta | iota kappa | lambda mu | nu xi |',
                    '', '```python', 'x = "' + 'a'.repeat(200) + '"', 'print(x)', '```', '',
                    '- [x] done task', '- [ ] open task with a fairly long description that wraps',
                    '', '> A quoted line that is long enough to wrap on a phone screen nicely.', '',
                    'Inline `code_with_a_very_long_identifier_name_that_cannot_break_easily` here.'].join('\\n');
                  try { const m = await import('/js/shared/markdown.js');
                    const host = document.querySelector('#messages') || document.body;
                    const d = document.createElement('div');
                    d.className='message assistant'; d.id='fix10-rich';
                    const inner=document.createElement('div');
                    inner.className='msg-content';
                    d.appendChild(inner); host.appendChild(d);
                    m.renderRichMarkdown(inner, md);
                    return {ok:true, len:inner.innerHTML.length};
                  } catch(e){ return {ok:false, err:String(e).slice(0,200)}; } }""")
            print(f"rich inject: {rich}")
            page.wait_for_timeout(800)
            m = page.evaluate(fix9.AUDIT)
            print(f"[filled-rich 360] over={m['overflow']} small={m['smallN']} "
                  f"{m['small'][:6]} tables={m['tables']} strips={m['strips']}")
            richm = page.evaluate(
                """() => { const d=document.getElementById('fix10-rich');
                  if(!d) return null;
                  const tbl=d.querySelector('table');
                  const scroller=tbl?.closest('.table-scroll')||tbl?.parentElement;
                  const pre=d.querySelector('pre');
                  const copy=d.querySelector('.copy-code-btn,button');
                  const cr=copy?.getBoundingClientRect();
                  return {docOver:document.documentElement.scrollWidth-innerWidth,
                    richW:Math.round(d.getBoundingClientRect().width),
                    tableScroll:scroller?{cls:scroller.className, tab:scroller.tabIndex,
                      role:scroller.getAttribute('role'),
                      label:scroller.getAttribute('aria-label'),
                      sw:scroller.scrollWidth, cw:scroller.clientWidth}:null,
                    preScroll:pre?{tab:pre.tabIndex, sw:pre.scrollWidth,
                      cw:pre.clientWidth}:null,
                    copyBtn:copy?{n:copy.getAttribute('aria-label')||copy.innerText,
                      w:Math.round(cr.width), h:Math.round(cr.height)}:null,
                    links:[...d.querySelectorAll('a')].map(a=>({
                      w:Math.round(a.getBoundingClientRect().width),
                      wrap:getComputedStyle(a).overflowWrap}))}; }""")
            print(f"rich metrics: {json.dumps(richm)}")
            check("filled rich chat: no page overflow at 360",
                  bool(richm and richm["docOver"] <= 1), str(richm))
            # sidebar drawer with 16 long chats at 320
            page.set_viewport_size({"width": 320, "height": 640})
            page.wait_for_timeout(600)
            m = page.evaluate(fix9.AUDIT)
            print(f"[filled 320] over={m['overflow']} small={m['smallN']} {m['small'][:5]}")
            a = page.evaluate(ARIA)
            print(f"[filled aria] {json.dumps({k:v for k,v in a.items() if v})[:600]}")
            ctx.close()

        if not only or "tabs" in only:
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix10ui")
            for feat in FEATURES[:12]:
                base.show(page, feat, 500)
            tabs = page.evaluate(
                """() => { const strip=document.querySelector('#tabStrip,.tab-strip');
                  const tabs=[...document.querySelectorAll('[role="tab"]')]
                    .filter(t=>t.checkVisibility());
                  const active=tabs.find(t=>t.getAttribute('aria-selected')==='true');
                  const ar=active?.getBoundingClientRect();
                  const closes=[...document.querySelectorAll('.tab-close,[aria-label^="Close"]')]
                    .filter(t=>t.checkVisibility()).map(t=>{const r=t.getBoundingClientRect();
                      return {n:t.getAttribute('aria-label'),w:Math.round(r.width),
                        h:Math.round(r.height)};});
                  return {nTabs:tabs.length,
                    titles:tabs.map(t=>({t:(t.innerText||'').trim().slice(0,24),
                      title:t.title||'', w:Math.round(t.getBoundingClientRect().width)})),
                    activeInView:!!ar&&ar.left>=-1&&ar.right<=innerWidth+1,
                    activeRect:ar?[Math.round(ar.left),Math.round(ar.right)]:null,
                    stripScroll:strip?{sw:strip.scrollWidth,cw:strip.clientWidth,
                      mask:getComputedStyle(strip).maskImage!=='none'}:null,
                    closes:closes.slice(0,4), closeN:closes.length,
                    over:document.documentElement.scrollWidth-innerWidth}; }""")
            print(f"[many-tabs 360] {json.dumps(tabs)[:1200]}")
            check("many tabs: active tab visible, no page overflow",
                  bool(tabs["activeInView"] and tabs["over"] <= 1), str(tabs)[:300])
            ctx.close()

        if not only or "dialogs" in only:
            ctx = new_ctx(320, 640, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix10ui")
            page.wait_for_timeout(800)
            # command palette via keyboard
            page.evaluate("() => document.activeElement?.blur()")
            for label, keys in [("palette", "Control+p")]:
                page.keyboard.press(keys)
                page.wait_for_timeout(700)
                dlg = page.evaluate(
                    """() => { const d=[...document.querySelectorAll(
                        '[role="dialog"],[role="alertdialog"],dialog[open]')]
                        .find(e=>e.checkVisibility());
                      const vis=!!d;
                      if(!vis) return {open:false,
                        focus:(document.activeElement?.getAttribute('aria-label')
                          ||document.activeElement?.id||document.activeElement?.tagName)};
                      const r=d.getBoundingClientRect();
                      return {open:true, role:d.getAttribute('role'),
                        modal:d.getAttribute('aria-modal'),
                        label:d.getAttribute('aria-label'),
                        labelledby:d.getAttribute('aria-labelledby'),
                        labelledbyOk:!d.getAttribute('aria-labelledby')
                          ||!!document.getElementById(d.getAttribute('aria-labelledby')),
                        rect:[Math.round(r.x),Math.round(r.y),Math.round(r.width),
                              Math.round(r.height)],
                        over:document.documentElement.scrollWidth-innerWidth,
                        focusIn:d.contains(document.activeElement),
                        focusName:(document.activeElement?.getAttribute('aria-label')
                          ||document.activeElement?.placeholder
                          ||document.activeElement?.id||'')}; }""")
                print(f"[dialog {label} 320] {dlg}")
                if dlg.get("open"):
                    # Tab trap: 25 tabs stay inside
                    inside = True
                    for _ in range(25):
                        page.keyboard.press("Tab")
                        page.wait_for_timeout(40)
                        inside = page.evaluate(
                            """() => { const d=[...document.querySelectorAll(
                                '[role="dialog"],[role="alertdialog"],dialog[open]')]
                                .find(e=>e.checkVisibility());
                              return !d||d.contains(document.activeElement); }""")
                        if not inside:
                            break
                    print(f"    trap holds: {inside}")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(500)
                    after = page.evaluate(
                        """() => ({open:!![...document.querySelectorAll(
                            '[role="dialog"],[role="alertdialog"]')]
                            .find(d=>d.checkVisibility()),
                          focus:(document.activeElement?.getAttribute('aria-label')
                            ||document.activeElement?.id
                            ||document.activeElement?.tagName)})""")
                    print(f"    after Escape: {after}")
                    check(f"dialog {label}: fits 320, labelled, traps, Esc closes",
                          bool(dlg["over"] <= 1 and dlg["labelledbyOk"] and inside
                               and not after["open"]), f"{dlg} {after}")
            ctx.close()

        if not only or "stress" in only:
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix10ui")
            page.wait_for_timeout(800)
            # long draft growth cap
            page.locator("#messageInput").fill("line of draft text\n" * 60)
            page.wait_for_timeout(500)
            comp = page.evaluate(
                """() => { const el=document.getElementById('messageInput');
                  const r=el.getBoundingClientRect();
                  const send=document.querySelector('#sendBtn,.send-btn');
                  return {h:Math.round(r.height), y:Math.round(r.y),
                    scrollable:el.scrollHeight>el.clientHeight,
                    sendVis:send?send.checkVisibility():null,
                    over:document.documentElement.scrollWidth-innerWidth}; }""")
            print(f"[composer long draft] {comp}")
            # phone keyboard: short viewport
            page.set_viewport_size({"width": 360, "height": 380})
            page.wait_for_timeout(600)
            comp2 = page.evaluate(
                """() => { const el=document.getElementById('messageInput');
                  const r=el.getBoundingClientRect();
                  const send=document.querySelector('#sendBtn,.send-btn');
                  const sr=send?.getBoundingClientRect();
                  return {inputY:Math.round(r.y), inputBottom:Math.round(r.bottom),
                    vh:innerHeight, sendBottom:sr?Math.round(sr.bottom):null,
                    sendInView:!!sr&&sr.bottom<=innerHeight&&sr.top>=0}; }""")
            print(f"[composer keyboard viewport] {comp2}")
            check("composer + send stay in view with keyboard up",
                  bool(comp2["sendInView"] and comp2["inputBottom"] <= 380), str(comp2))
            page.set_viewport_size({"width": 320, "height": 640})
            page.evaluate("() => document.getElementById('messageInput').value=''")
            # toast stacking x4
            page.evaluate(
                """async () => { const m=await import('/js/shared/toast.js');
                  for(let i=0;i<4;i++) m.showToast({type:i%2?'error':'success',
                    title:'Notice '+(i+1),
                    message:'A fairly long notification message that wraps on a small phone screen.',
                    duration:60000}); }""")
            page.wait_for_timeout(800)
            toasts = page.evaluate(
                """() => { const ts=[...document.querySelectorAll('[data-test-id="toast"]')]
                    .filter(t=>t.checkVisibility());
                  const rects=ts.map(t=>{const r=t.getBoundingClientRect();
                    return [Math.round(r.x),Math.round(r.y),Math.round(r.width),
                            Math.round(r.height)];});
                  let overlap=false;
                  for(let i=0;i<rects.length;i++)for(let j=i+1;j<rects.length;j++){
                    const a=rects[i],b=rects[j];
                    if(a[0]<b[0]+b[2]&&b[0]<a[0]+a[2]&&a[1]<b[1]+b[3]&&b[1]<a[1]+a[3])
                      overlap=true; }
                  return {n:ts.length, rects, overlap,
                    over:document.documentElement.scrollWidth-innerWidth,
                    live:ts.map(t=>t.getAttribute('role'))}; }""")
            print(f"[toast stack 320] {toasts}")
            check("toast stack: no overlap/overflow at 320",
                  bool(not toasts["overlap"] and toasts["over"] <= 1), str(toasts))
            # offline telling
            ctx.set_offline(True)
            page.wait_for_timeout(1500)
            off = page.evaluate(
                """() => ({banner:[...document.querySelectorAll(
                      '[role="alert"],[role="status"],.offline-banner,[class*="offline"]')]
                      .filter(e=>e.checkVisibility())
                      .map(e=>(e.innerText||'').trim().slice(0,80)),
                    onLine:navigator.onLine})""")
            print(f"[offline] {off}")
            ctx.set_offline(False)
            page.wait_for_timeout(1200)
            # separators + sliders keyboard semantics (desktop width)
            page.set_viewport_size({"width": 1280, "height": 900})
            base.show(page, "settings", 1000)
            sem = page.evaluate(
                """() => ({seps:[...document.querySelectorAll('[role="separator"]')]
                      .filter(e=>e.checkVisibility()).map(e=>({
                        label:e.getAttribute('aria-label'), tab:e.tabIndex,
                        now:e.getAttribute('aria-valuenow'),
                        min:e.getAttribute('aria-valuemin'),
                        max:e.getAttribute('aria-valuemax')})),
                    sliders:[...document.querySelectorAll('input[type="range"]')]
                      .filter(e=>e.checkVisibility()).slice(0,6).map(e=>({
                        label:e.getAttribute('aria-label')
                          ||(e.id&&document.querySelector('label[for="'+e.id+'"]')?.innerText)||'',
                        val:e.value, valuetext:e.getAttribute('aria-valuetext'),
                        h:Math.round(e.getBoundingClientRect().height)}))})""")
            print(f"[separator/slider] {json.dumps(sem)[:900]}")
            ctx.close()

        if not only or "extra" in only:
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix10ui")
            page.wait_for_timeout(1000)
            # attachment chip target (real file input)
            fi = page.locator('input[type="file"]').first
            print(f"file inputs={page.locator('input[type=file]').count()}")
            try:
                fi.set_input_files({"name": "a-very-long-attachment-file-name-for-notes.txt",
                                    "mimeType": "text/plain",
                                    "buffer": b"hello attachment"})
                page.wait_for_timeout(1200)
            except Exception as e:
                print(f"attach failed: {e}")
            chip = page.evaluate(
                """() => { const chips=[...document.querySelectorAll(
                      '.file-chip,[class*="attachment"]')]
                      .filter(e=>e.checkVisibility());
                    return {chips:chips.map(c=>({cls:c.className.toString().slice(0,40),
                        text:(c.innerText||'').trim().slice(0,60),
                        w:Math.round(c.getBoundingClientRect().width),
                        btns:[...c.querySelectorAll('button')].map(b=>({
                          n:b.getAttribute('aria-label')||b.innerText,
                          w:Math.round(b.getBoundingClientRect().width),
                          h:Math.round(b.getBoundingClientRect().height)}))})),
                      over:document.documentElement.scrollWidth-innerWidth}; }""")
            print(f"[attachment chip] {json.dumps(chip)[:800]}")
            # send a real message (mock provider) -> message actions
            page.locator("#messageInput").fill("Hello Sangam, please reply briefly.")
            page.keyboard.press("Enter")
            page.wait_for_timeout(5000)
            msg = page.evaluate(
                """() => { const acts=[...document.querySelectorAll('.msg-action-btn')]
                      .filter(e=>e.checkVisibility());
                    return {msgs:document.querySelectorAll('.msg').length,
                      actions:acts.map(b=>({n:b.getAttribute('aria-label')||b.innerText.trim(),
                        w:Math.round(b.getBoundingClientRect().width),
                        h:Math.round(b.getBoundingClientRect().height),
                        op:getComputedStyle(b.closest('.msg-actions')||b).opacity})),
                      over:document.documentElement.scrollWidth-innerWidth,
                      lastText:(document.querySelector('.msg:last-child')?.innerText||'').slice(0,160)}; }""")
            print(f"[sent message] {json.dumps(msg)[:1000]}")
            m = page.evaluate(fix9.AUDIT)
            print(f"[sent audit] over={m['overflow']} small={m['smallN']} {m['small'][:6]}")
            # code theme explicit mismatch via body attr (what appearance sets)
            for theme, code in [("dark", "github"), ("light", "github-dark")]:
                page.evaluate(
                    """([theme, code]) => { document.documentElement
                        .setAttribute('data-theme', theme);
                      document.body.setAttribute('data-code-theme', code); }""",
                    [theme, code])
                page.wait_for_timeout(400)
                ct = page.evaluate(
                    """async () => { const m=await import('/js/shared/markdown.js');
                      const host=document.getElementById('fix10-ct')
                        || document.createElement('div');
                      host.id='fix10-ct'; host.className='msg-content';
                      document.querySelector('#messages')?.appendChild(host);
                      m.renderRichMarkdown(host, ['```python','def f(x):','    return 42  # note','```'].join(String.fromCharCode(10)));
                      const cb=host.querySelector('.code-block');
                      const kw=host.querySelector('.hljs-keyword');
                      const hdr=host.querySelector('.code-block-header');
                      return {cbBg:cb?getComputedStyle(cb).backgroundColor:null,
                        kw:kw?getComputedStyle(kw).color:null,
                        hdrColor:hdr?getComputedStyle(hdr).color:null,
                        codeColor:getComputedStyle(host.querySelector('code')).color}; }""")
                print(f"[codetheme-real {theme}+{code}] {ct}")
            page.evaluate(
                """() => { document.documentElement.setAttribute('data-theme','light');
                  document.body.removeAttribute('data-code-theme');
                  document.getElementById('fix10-ct')?.remove(); }""")
            ctx.close()
            # welcome + login at largest font, 320
            ctx = new_ctx(320, 640, touch=True)
            page = ctx.new_page()
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1000)
            page.evaluate("() => document.documentElement.style.fontSize='20px'")
            page.wait_for_timeout(400)
            m = page.evaluate(fix9.AUDIT)
            print(f"[welcome bigfont 320] over={m['overflow']} small={m['smallN']} {m['small'][:5]}")
            page.get_by_role("button", name="Begin").click()
            page.wait_for_timeout(600)
            m = page.evaluate(fix9.AUDIT)
            print(f"[login bigfont 320] over={m['overflow']} small={m['smallN']} {m['small'][:5]}")
            a = page.evaluate(ARIA)
            print(f"[login aria] {json.dumps({k:v for k,v in a.items() if v})[:500]}")
            ctx.close()
        browser.close()
    bad = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} checks pass; fails={bad}")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def copyfile(self, s, o):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(s, o)


def main():
    scratch = Path("/dev/shm/sangam-fix10b")
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-fix10u-", dir=scratch) as tmp:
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
        with (scratch / "backend.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, "-u", "-c", base.BOOT.format(port=port)],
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
                frontend.shutdown()


if __name__ == "__main__":
    main()
