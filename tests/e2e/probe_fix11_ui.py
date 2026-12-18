"""FIX11-UI probe: new angles vs fix2-10.

Structure (headings/landmarks/lang/title, positive tabindex,
aria-hidden focusable, placeholder-only labels, vague links, radio
groups, canvas alternatives), WCAG 1.4.12 text-spacing override,
pseudo-localisation +40% text expansion, prefers-reduced-motion,
focus-visible indicator on real Tab walks, iOS input-zoom font size
(<16px) on touch, placeholder + non-text (border/focus-ring) contrast,
interactive-target overlap on touch, custom-accent extremes.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix11_ui.py
     F11_FEATS=home,settings F11_ONLY=structure,spacing,pseudo,motion,focus,inputs,contrast,overlap,accent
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


STRUCTURE = r"""() => {
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]')
      && !el.classList.contains('sr-only') && !el.closest('.sr-only'); }
    catch(e){ return false; } };
  const nm = el => (el.getAttribute('aria-label')||el.innerText||el.placeholder
    ||el.id||el.tagName).trim().replace(/\s+/g,' ').slice(0,42);
  // headings in the visible tool surface (exclude sidebar chrome)
  const main = document.querySelector('main') || document.body;
  const heads=[...main.querySelectorAll('h1,h2,h3,h4,h5,h6')]
    .filter(h=>vis(h)||h.classList.contains('sr-only'));
  const levels=heads.map(h=>+h.tagName[1]);
  const jumps=[]; let prev=0;
  heads.forEach((h,i)=>{ const l=levels[i];
    if(prev && l>prev+1) jumps.push('h'+prev+'->h'+l+' "'+nm(h)+'"');
    if(!prev && l>2) jumps.push('first=h'+l+' "'+nm(h)+'"');
    prev=l; });
  const emptyHeads=heads.filter(h=>!(h.innerText||'').trim()
    && !h.getAttribute('aria-label')).map(h=>h.tagName+'.'+h.className);
  const landmarks={};
  for(const el of document.querySelectorAll(
      'main,nav,header,footer,aside,[role="main"],[role="navigation"],[role="banner"],[role="contentinfo"],[role="complementary"]'))
    if(vis(el)){ const k=el.getAttribute('role')||el.tagName.toLowerCase();
      landmarks[k]=(landmarks[k]||0)+1; }
  const posTab=[...document.querySelectorAll('[tabindex]')]
    .filter(e=>vis(e)&&e.tabIndex>0).map(e=>nm(e)+' tab='+e.tabIndex);
  // focusable inside aria-hidden (visible)
  const ahFocus=[];
  for(const el of document.querySelectorAll('[aria-hidden="true"]')){
    for(const f of el.querySelectorAll('button,a[href],input,select,textarea,[tabindex]')){
      const r=f.getBoundingClientRect();
      if(f.tabIndex>=0 && !f.disabled && r.width>0 && r.height>0
         && getComputedStyle(f).visibility!=='hidden')
        ahFocus.push(nm(f)); } }
  // form controls with no programmatic label (placeholder does not count)
  const noLabel=[];
  for(const el of document.querySelectorAll('input,select,textarea')){
    if(!vis(el)||['hidden','submit','button','reset','image'].includes(el.type)) continue;
    const labelled = el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')
      || el.closest('label')
      || (el.id && document.querySelector('label[for="'+CSS.escape(el.id)+'"]'))
      || el.title;
    if(!labelled) noLabel.push(el.tagName+' type='+(el.type||'')+' ph="'
      +(el.placeholder||'').slice(0,30)+'" cls='+(el.className||'').toString().slice(0,28)); }
  // vague link purpose
  const vague=[];
  for(const a of document.querySelectorAll('a[href]')){
    if(!vis(a)) continue;
    const t=(a.getAttribute('aria-label')||a.innerText||'').trim().toLowerCase();
    if(['click here','here','link','more','read more','this','go'].includes(t))
      vague.push(t+' -> '+(a.getAttribute('href')||'').slice(0,40)); }
  // radio groups without group label
  const radioGroups={};
  for(const r of document.querySelectorAll('input[type="radio"]')){
    if(!vis(r)) continue;
    (radioGroups[r.name||'(unnamed)']=radioGroups[r.name||'(unnamed)']||[]).push(r); }
  const radioNoGroup=[];
  for(const [name,rs] of Object.entries(radioGroups)){
    const grouped=rs.some(r=>r.closest('fieldset,[role="radiogroup"],[role="group"]'));
    if(rs.length>1 && !grouped) radioNoGroup.push(name+' x'+rs.length); }
  const fieldsetNoLegend=[...document.querySelectorAll('fieldset')].filter(vis)
    .filter(f=>!f.querySelector('legend')).length;
  // canvas alternatives
  const canvasNoAlt=[...document.querySelectorAll('canvas')].filter(vis)
    .filter(c=>!c.getAttribute('aria-label')&&!c.getAttribute('role')
      &&!(c.innerText||'').trim())
    .map(c=>(c.className||c.id||'canvas').toString().slice(0,36));
  // images: no dimensions (CLS risk) + empty-src
  const imgs=[...document.querySelectorAll('img')].filter(vis);
  const imgNoDims=imgs.filter(i=>!i.hasAttribute('width')&&!i.hasAttribute('height')
    && getComputedStyle(i).aspectRatio==='auto').length;
  // svg focusable / role img without name
  const svgBad=[...document.querySelectorAll('svg')].filter(vis)
    .filter(s=>s.getAttribute('tabindex')!==null && +s.getAttribute('tabindex')>=0
      || (s.getAttribute('role')==='img' && !s.getAttribute('aria-label')
          && !s.querySelector('title'))).length;
  // list structure: li outside ul/ol/menu, ul with non-li children
  const orphanLi=[...document.querySelectorAll('li')].filter(vis)
    .filter(li=>!li.closest('ul,ol,menu,[role="list"],[role="listbox"],[role="menu"]')).length;
  // tables without caption/aria-label (only if >1 row: data table)
  const tblNoCap=[...document.querySelectorAll('table')].filter(vis)
    .filter(t=>t.rows.length>1 && !t.caption && !t.getAttribute('aria-label')
      && !t.getAttribute('aria-labelledby')).length;
  // details without summary first child
  const detailsBad=[...document.querySelectorAll('details')].filter(vis)
    .filter(d=>!d.querySelector(':scope > summary')).length;
  return {lang:document.documentElement.lang||'', title:document.title,
    h1:levels.filter(l=>l===1).length, heads:levels.length,
    jumps:jumps.slice(0,5), emptyHeads:emptyHeads.slice(0,4), landmarks,
    posTab:posTab.slice(0,6), ahFocus:[...new Set(ahFocus)].slice(0,6),
    noLabel:[...new Set(noLabel)].slice(0,8), noLabelN:noLabel.length,
    vague, radioNoGroup, fieldsetNoLegend,
    canvasNoAlt:[...new Set(canvasNoAlt)].slice(0,6),
    imgN:imgs.length, imgNoDims, svgBad, orphanLi, tblNoCap, detailsBad};
}"""

OVERLAP = r"""() => {
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]')
      && !el.classList.contains('sr-only') && !el.closest('.sr-only'); }
    catch(e){ return false; } };
  const nm = el => (el.getAttribute('aria-label')||el.innerText||el.id
    ||el.tagName).trim().replace(/\s+/g,' ').slice(0,30);
  const els=[...document.querySelectorAll(
    'button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')]
    .filter(e=>vis(e)&&!e.disabled
      && !['checkbox','radio','range','hidden','file'].includes(e.type)
      && !(e.tagName==='A'&&e.closest('p,li,td'))
      && parseFloat(getComputedStyle(e).opacity)>=0.05)
    .map(e=>{ let r=e.getBoundingClientRect();
      let box={left:r.left,top:r.top,right:r.right,bottom:r.bottom};
      // clip by overflow ancestors: scrolled-out tabs are not on screen
      for(let n=e.parentElement;n&&n!==document.body;n=n.parentElement){
        const cs=getComputedStyle(n);
        if(['hidden','clip','auto','scroll'].includes(cs.overflowX)
           ||['hidden','clip','auto','scroll'].includes(cs.overflowY)){
          const nr=n.getBoundingClientRect();
          if(['hidden','clip','auto','scroll'].includes(cs.overflowX)){
            box.left=Math.max(box.left,nr.left); box.right=Math.min(box.right,nr.right); }
          if(['hidden','clip','auto','scroll'].includes(cs.overflowY)){
            box.top=Math.max(box.top,nr.top); box.bottom=Math.min(box.bottom,nr.bottom); } } }
      box.left=Math.max(box.left,0); box.top=Math.max(box.top,0);
      box.right=Math.min(box.right,innerWidth); box.bottom=Math.min(box.bottom,innerHeight);
      return {e,r:box}; })
    .filter(x=>x.r.right-x.r.left>8&&x.r.bottom-x.r.top>8);
  const bad=[];
  for(let i=0;i<els.length;i++) for(let j=i+1;j<els.length;j++){
    const a=els[i],b=els[j];
    if(a.e.contains(b.e)||b.e.contains(a.e)) continue;
    // toast-over-content is transient by design; toast-over-chrome is
    // proven clear by the geometry section (y=112 below 106px chrome)
    if(a.e.classList.contains('toast-close')||b.e.classList.contains('toast-close')) continue;
    const ox=Math.min(a.r.right,b.r.right)-Math.max(a.r.left,b.r.left);
    const oy=Math.min(a.r.bottom,b.r.bottom)-Math.max(a.r.top,b.r.top);
    if(ox>4&&oy>4) bad.push(nm(a.e)+' <> '+nm(b.e)+' '+Math.round(ox)+'x'+Math.round(oy)); }
  return {n:els.length, overlap:[...new Set(bad)].slice(0,8), overlapN:bad.length};
}"""

INPUTS = r"""() => {
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]'); }
    catch(e){ return false; } };
  const smallFont=[], telNoMode=[];
  for(const el of document.querySelectorAll('input,select,textarea')){
    if(!vis(el)||['hidden','checkbox','radio','file','color','range','submit','button'].includes(el.type)) continue;
    const fs=parseFloat(getComputedStyle(el).fontSize);
    if(fs<16) smallFont.push((el.getAttribute('aria-label')||el.placeholder||el.id||el.type)
      .toString().slice(0,32)+' '+fs+'px');
    const hint=((el.placeholder||'')+' '+(el.getAttribute('aria-label')||'')).toLowerCase();
    if(/phone|mobile|tel\b/.test(hint)&&el.type==='text'&&!el.inputMode)
      telNoMode.push(hint.slice(0,32)); }
  return {smallFont:[...new Set(smallFont)].slice(0,8), smallFontN:smallFont.length,
    telNoMode};
}"""

CONTRAST_NONTEXT = r"""() => {
  const parse=c=>{ if(!c) return null; const m=c.match(/[\d.]+/g);
    if(!m) return null; const n=m.map(Number);
    if(c.startsWith('color(srgb')) return {r:n[0]*255,g:n[1]*255,b:n[2]*255,a:n.length>3?n[3]:1};
    return {r:n[0],g:n[1],b:n[2],a:n.length>3?n[3]:1}; };
  const lum=({r,g,b})=>{const f=v=>{v/=255;
    return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
    return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
  const over=(fg,bg)=>({r:fg.r*fg.a+bg.r*(1-fg.a),g:fg.g*fg.a+bg.g*(1-fg.a),
    b:fg.b*fg.a+bg.b*(1-fg.a),a:1});
  const ratio=(a,b)=>{const L1=lum(a),L2=lum(b);
    return (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);};
  const bgOf=el=>{let layers=[],n=el;
    while(n&&n!==document.documentElement){const c=parse(getComputedStyle(n).backgroundColor);
      if(c&&c.a>0)layers.push(c); if(c&&c.a>=1)break; n=n.parentElement;}
    let bg={r:255,g:255,b:255,a:1};
    for(const l of layers.reverse()) bg=over(l,bg);
    return bg;};
  const vis=el=>{try{const r=el.getBoundingClientRect();
    return el.checkVisibility({checkVisibilityCSS:true})&&r.width>0&&r.height>0
      &&!el.closest('[aria-hidden="true"],[inert],.sr-only');}catch(e){return false;}};
  const nm=el=>(el.getAttribute('aria-label')||el.placeholder||el.id||el.tagName)
    .toString().slice(0,32);
  const phBad=[], borderBad=[];
  for(const el of document.querySelectorAll('input,select,textarea')){
    if(!vis(el)||['hidden','checkbox','radio','file','color','range'].includes(el.type)) continue;
    const bg=bgOf(el);
    if(el.placeholder){
      try{ const ps=getComputedStyle(el,'::placeholder');
        let fg=parse(ps.color); const op=parseFloat(ps.opacity);
        if(fg){ fg={...fg,a:fg.a*(isNaN(op)?1:op)};
          const r=ratio(fg.a<1?over(fg,bg):fg,bg);
          if(r<4.5) phBad.push(nm(el)+' '+r.toFixed(2)+':1'); } }catch(e){} }
    const s=getComputedStyle(el);
    const bw=parseFloat(s.borderTopWidth);
    if(bw>0 && s.borderTopStyle!=='none'){
      let bc=parse(s.borderTopColor);
      if(bc){ const outside=bgOf(el.parentElement||el);
        const r=ratio(bc.a<1?over(bc,outside):bc,outside);
        if(r<3) borderBad.push(nm(el)+' '+r.toFixed(2)+':1 '+s.borderTopColor); } } }
  // focus-ring token vs grounds
  const cs=getComputedStyle(document.documentElement);
  const tok=n=>cs.getPropertyValue(n).trim();
  const probe=document.createElement('div'); document.body.appendChild(probe);
  const resolve=v=>{ probe.style.color=v; return parse(getComputedStyle(probe).color); };
  const ring=resolve(tok('--focus-ring'));
  const grounds={};
  for(const g of ['--bg-base','--bg-surface','--bg-elevated','--bg-elevated-2'])
    { const c=resolve(tok(g)); if(c&&ring) grounds[g]=+ratio(ring,c).toFixed(2); }
  probe.remove();
  return {phBad:[...new Set(phBad)].slice(0,8), phBadN:phBad.length,
    borderBad:[...new Set(borderBad)].slice(0,8), borderBadN:borderBad.length,
    ring:tok('--focus-ring'), grounds,
    accent:tok('--accent'), onAccent:tok('--on-accent')};
}"""

MOTION = r"""() => {
  const vis=el=>{try{const r=el.getBoundingClientRect();
    return el.checkVisibility({checkVisibilityCSS:true})&&r.width>0&&r.height>0
      &&!el.closest('[aria-hidden="true"],[inert]');}catch(e){return false;}};
  const dur=v=>Math.max(0,...v.split(',').map(x=>{
    x=x.trim(); return x.endsWith('ms')?parseFloat(x):parseFloat(x)*1000; }));
  const anim=[], trans=[];
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)) continue;
    const s=getComputedStyle(el);
    if(s.animationName!=='none' && dur(s.animationDuration)>10)
      anim.push((el.className||el.tagName).toString().slice(0,36)+' '+s.animationName+' '+s.animationDuration);
    if(dur(s.transitionDuration)>10)
      trans.push((el.className||el.tagName).toString().slice(0,36)+' '+s.transitionDuration); }
  return {anim:[...new Set(anim)].slice(0,8), animN:new Set(anim).size,
    trans:[...new Set(trans)].slice(0,8), transN:new Set(trans).size,
    scroll:getComputedStyle(document.documentElement).scrollBehavior};
}"""


def run(furl, burl):  # noqa: PLR0912, PLR0915
    base.api(burl, "/api/auth/register",
             {"username": "fix11ui", "password": "Probe-Test-Password-123"})
    feats = (os.environ.get("F11_FEATS", "").split(",")
             if os.environ.get("F11_FEATS") else FEATURES)
    only = os.environ.get("F11_ONLY", "")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def new_ctx(w, h, touch=False, **kw):
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=touch, is_mobile=touch,
                                      service_workers="block", **kw)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            return ctx

        if not only or "structure" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:140]))
            base.login_ui(page, furl, "fix11ui")
            tot = {}
            for feat in feats:
                base.show(page, feat, 800)
                m = page.evaluate(STRUCTURE)
                flags = {k: v for k, v in m.items()
                         if v and k not in ("title", "lang", "landmarks", "heads")}
                for k in ("jumps", "emptyHeads", "posTab", "ahFocus", "vague",
                          "radioNoGroup", "canvasNoAlt"):
                    tot[k] = tot.get(k, 0) + len(m[k])
                for k in ("noLabelN", "fieldsetNoLegend", "imgNoDims", "svgBad",
                          "orphanLi", "tblNoCap", "detailsBad"):
                    tot[k] = tot.get(k, 0) + m[k]
                tot["h1not1"] = tot.get("h1not1", 0) + (m["h1"] != 1)
                print(f"[struct {feat}] lang={m['lang']} h1={m['h1']} heads={m['heads']} "
                      f"landmarks={m['landmarks']} title={m['title']!r}"
                      + (f" FLAGS {json.dumps(flags)[:650]}" if flags else ""))
            print(f"structure totals {tot} errs={errs[:3]}")
            check("structure: no positive tabindex", tot.get("posTab", 0) == 0, str(tot))
            check("structure: no focusable in aria-hidden", tot.get("ahFocus", 0) == 0, str(tot))
            check("structure: every form control labelled", tot.get("noLabelN", 0) == 0, str(tot))
            ctx.close()

        if not only or "spacing" in only:
            # WCAG 1.4.12 text spacing, phone width, all screens
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            tot_over = tot_clip = 0
            for feat in feats:
                base.show(page, feat, 700)
                page.add_style_tag(content=(
                    "*{line-height:1.5!important;letter-spacing:.12em!important;"
                    "word-spacing:.16em!important}"
                    "p{margin-bottom:2em!important}"))
                page.wait_for_timeout(250)
                m = page.evaluate(fix9.AUDIT)
                tot_over += m["overflow"] > 1
                tot_clip += len(m["clipped"])
                if m["overflow"] > 1 or m["clipped"]:
                    print(f"[textspacing {feat}] over={m['overflow']} clipped={m['clipped']}")
                page.evaluate(
                    "() => document.querySelectorAll('style').forEach(s=>{"
                    "if(s.textContent.includes('letter-spacing:.12em'))s.remove();})")
            print(f"textspacing: overflowScreens={tot_over} clipped={tot_clip}")
            check("text-spacing 1.4.12: zero overflow at 360", tot_over == 0)
            ctx.close()

        if not only or "pseudo" in only:
            # pseudo-localisation: +40% longer words, phone + desktop subset
            for w, h, touch, tag in [(360, 740, True, "360"), (1280, 900, False, "1280")]:
                ctx = new_ctx(w, h, touch=touch)
                page = ctx.new_page()
                base.login_ui(page, furl, "fix11ui")
                tot_over = tot_clip = 0
                for feat in feats:
                    base.show(page, feat, 700)
                    page.evaluate(r"""() => {
                      const walker=document.createTreeWalker(document.body,
                        NodeFilter.SHOW_TEXT,{acceptNode:n=>{
                          const p=n.parentElement;
                          if(!p||p.closest('script,style,textarea,input,code,pre,.sr-only,[data-pseudo]'))
                            return NodeFilter.FILTER_REJECT;
                          try{ if(!p.checkVisibility()) return NodeFilter.FILTER_REJECT; }
                          catch(e){ return NodeFilter.FILTER_REJECT; }
                          return n.textContent.trim().length>1
                            ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT; }});
                      const nodes=[]; while(walker.nextNode()) nodes.push(walker.currentNode);
                      for(const n of nodes){
                        n.parentElement.dataset.pseudo='1';
                        n.textContent=n.textContent.replace(/[A-Za-z]{3,}/g,
                          w=>w+'x'.repeat(Math.max(1,Math.round(w.length*0.4)))); } }""")
                    page.wait_for_timeout(200)
                    m = page.evaluate(fix9.AUDIT)
                    tot_over += m["overflow"] > 1
                    tot_clip += len(m["clipped"])
                    if m["overflow"] > 1 or m["clipped"]:
                        print(f"[pseudo+40% {tag} {feat}] over={m['overflow']} "
                              f"clipped={m['clipped'][:4]}")
                print(f"pseudo+40% {tag}: overflowScreens={tot_over} clipped={tot_clip}")
                check(f"pseudo-loc +40% {tag}: zero overflow", tot_over == 0)
                ctx.close()

        if not only or "motion" in only:
            ctx = new_ctx(1280, 900, reduced_motion="reduce")
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            tot_a = tot_t = 0
            for feat in feats:
                base.show(page, feat, 700)
                m = page.evaluate(MOTION)
                tot_a += m["animN"]; tot_t += m["transN"]
                if m["animN"] or m["transN"]:
                    print(f"[reduced-motion {feat}] anim={m['anim']} trans={m['trans']}")
            print(f"reduced-motion totals anim={tot_a} trans={tot_t}")
            check("reduced motion: no live animation/transition",
                  tot_a == 0 and tot_t == 0, f"{tot_a}/{tot_t}")
            # in-app setting path (body attr) without OS preference
            ctx2 = new_ctx(1280, 900)
            page2 = ctx2.new_page()
            base.login_ui(page2, furl, "fix11ui")
            page2.evaluate("() => document.body.dataset.reduceMotion='true'")
            page2.wait_for_timeout(400)
            m = page2.evaluate(MOTION)
            print(f"[in-app reduce-motion] {m}")
            ctx.close(); ctx2.close()

        if not only or "focus" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            for feat in ["home", "settings", "work.calendar", "library.skills",
                         "create.documents"]:
                base.show(page, feat, 900)
                page.evaluate("() => { document.activeElement?.blur();"
                              " window.scrollTo(0,0); }")
                seen, no_ind, stuck = [], [], 0
                for _ in range(70):
                    page.keyboard.press("Tab")
                    page.wait_for_timeout(45)
                    info = page.evaluate(r"""() => {
                      const el=document.activeElement;
                      if(!el||el===document.body) return {body:true};
                      const s=getComputedStyle(el);
                      const r=el.getBoundingClientRect();
                      return {name:(el.getAttribute('aria-label')||el.innerText
                          ||el.placeholder||el.id||el.tagName).trim()
                          .replace(/\s+/g,' ').slice(0,36),
                        tag:el.tagName, cls:(el.className||'').toString().slice(0,30),
                        outline:s.outlineStyle+' '+s.outlineWidth,
                        shadow:s.boxShadow!=='none',
                        inView:r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth}; }""")
                    if info.get("body"):
                        stuck += 1
                        if stuck > 2:
                            break
                        continue
                    key = info["name"] + info["cls"]
                    if key in seen:
                        break
                    seen.append(key)
                    has = (not info["outline"].startswith("none")
                           and not info["outline"].endswith(" 0px")) or info["shadow"]
                    if not has:
                        no_ind.append(f"{info['tag']} {info['name']} [{info['cls']}]")
                print(f"[focus-visible {feat}] stops={len(seen)} "
                      f"noIndicator={no_ind[:8]}")
            ctx.close()

        if not only or "inputs" in only:
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            tot = 0
            for feat in feats:
                base.show(page, feat, 700)
                m = page.evaluate(INPUTS)
                tot += m["smallFontN"]
                if m["smallFontN"] or m["telNoMode"]:
                    print(f"[inputs {feat}] <16px={m['smallFontN']} {m['smallFont']} "
                          f"tel={m['telNoMode']}")
            print(f"inputs <16px total={tot}")
            check("touch inputs >=16px (no iOS focus zoom)", tot == 0, str(tot))
            ctx.close()

        if not only or "contrast" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            for theme in ["light", "dark", "oled"]:
                page.evaluate(
                    "(t) => document.documentElement.setAttribute('data-theme', t)",
                    theme)
                page.wait_for_timeout(400)
                tot_ph = tot_bd = 0
                for feat in feats:
                    base.show(page, feat, 600)
                    m = page.evaluate(CONTRAST_NONTEXT)
                    tot_ph += m["phBadN"]; tot_bd += m["borderBadN"]
                    if m["phBadN"] or m["borderBadN"]:
                        print(f"[nontext {theme} {feat}] ph={m['phBad']} "
                              f"border={m['borderBad']}")
                    if feat == "home":
                        print(f"[tokens {theme}] ring={m['ring']} grounds={m['grounds']} "
                              f"accent={m['accent']} onAccent={m['onAccent']}")
                print(f"nontext {theme}: placeholderBad={tot_ph} borderBad={tot_bd}")
            ctx.close()

        if not only or "overlap" in only:
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            tot = 0
            for feat in feats:
                base.show(page, feat, 700)
                m = page.evaluate(OVERLAP)
                tot += m["overlapN"]
                if m["overlapN"]:
                    print(f"[overlap {feat}] n={m['n']} {m['overlap']}")
            print(f"target overlap total={tot}")
            check("touch targets do not overlap", tot == 0, str(tot))
            ctx.close()

        if not only or "accent" in only:
            # custom accent extremes through the real derivation path
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            base.show(page, "home", 900)
            for accent in ["#ffff00", "#ffffff", "#000000", "#ff00ff",
                           "#00ffff", "#7a7a7a", "#123456"]:
                out = page.evaluate(r"""async (accent) => {
                  const m = await import('/js/shared/theme_tokens.js');
                  const fn = m.applyThemeTokens || m.applyCustomTokens
                    || Object.values(m).find(v=>typeof v==='function');
                  let how='none';
                  try { if(m.applyThemeTokens){ m.applyThemeTokens(JSON.stringify({'--accent':accent})); how='applyThemeTokens'; } }
                  catch(e){ how='err '+e; }
                  await new Promise(r=>setTimeout(r,300));
                  const cs=getComputedStyle(document.documentElement);
                  const btn=document.querySelector('.btn-primary,[class*="primary"]');
                  return {how, accentVar:cs.getPropertyValue('--accent').trim(),
                    soft:cs.getPropertyValue('--accent-soft').trim(),
                    onAccent:cs.getPropertyValue('--on-accent').trim(),
                    btn:btn?{cls:btn.className.toString().slice(0,30),
                      bg:getComputedStyle(btn).backgroundColor,
                      fg:getComputedStyle(btn).color}:null}; }""", accent)
                print(f"[custom-accent {accent}] {out}")
            ctx.close()

        if not only or "extra" in only:
            # phone chrome geometry vs toast; switch/checkbox non-text;
            # chat + auth structure; menus keyboard journey
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            page.wait_for_timeout(600)
            geo = page.evaluate(r"""async () => {
              const rect = sel => { const e=document.querySelector(sel);
                if(!e) return null; const r=e.getBoundingClientRect();
                return {sel, x:Math.round(r.x), y:Math.round(r.y),
                  w:Math.round(r.width), h:Math.round(r.height),
                  bottom:Math.round(r.bottom), vis:e.checkVisibility()}; };
              const m=await import('/js/shared/toast.js');
              m.showToast({type:'error', title:'Could not save',
                message:'Your words are still here. Try again in a moment.',
                duration:60000});
              await new Promise(r=>setTimeout(r,600));
              const toast=document.querySelector('[data-test-id="toast"]');
              const tr=toast?.getBoundingClientRect();
              return {topbar:rect('.mobile-topbar'), tabstrip:rect('#tabStrip,.tab-strip'),
                bell:rect('[aria-label="Notifications"]'),
                toast:tr?{x:Math.round(tr.x),y:Math.round(tr.y),
                  w:Math.round(tr.width),h:Math.round(tr.height),
                  bottom:Math.round(tr.bottom)}:null,
                composer:rect('#composer,.composer-wrap')}; }""")
            print(f"[toast-geometry 360] {json.dumps(geo)}")
            ctx.close()
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            page.wait_for_timeout(800)
            chat = page.evaluate(STRUCTURE)
            print(f"[struct chat] {json.dumps(chat)[:700]}")
            # switch / checkbox / radio boundary contrast on skills+settings
            for feat in ["library.skills", "settings"]:
                base.show(page, feat, 900)
                sw = page.evaluate(r"""() => {
                  const parse=c=>{const m=(c||'').match(/[\d.]+/g); if(!m) return null;
                    const n=m.map(Number);
                    return c.startsWith('color(srgb')
                      ? {r:n[0]*255,g:n[1]*255,b:n[2]*255,a:n.length>3?n[3]:1}
                      : {r:n[0],g:n[1],b:n[2],a:n.length>3?n[3]:1};};
                  const lum=({r,g,b})=>{const f=v=>{v/=255;
                    return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
                    return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
                  const over=(fg,bg)=>({r:fg.r*fg.a+bg.r*(1-fg.a),
                    g:fg.g*fg.a+bg.g*(1-fg.a),b:fg.b*fg.a+bg.b*(1-fg.a),a:1});
                  const ratio=(a,b)=>{const L1=lum(a),L2=lum(b);
                    return +(((Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05))).toFixed(2);};
                  const bgOf=el=>{let layers=[],n=el;
                    while(n&&n!==document.documentElement){
                      const c=parse(getComputedStyle(n).backgroundColor);
                      if(c&&c.a>0)layers.push(c); if(c&&c.a>=1)break; n=n.parentElement;}
                    let bg={r:255,g:255,b:255,a:1};
                    for(const l of layers.reverse()) bg=over(l,bg); return bg;};
                  const out=[];
                  for(const el of document.querySelectorAll(
                      '.switch-track,input[type="checkbox"],input[type="radio"]')){
                    if(!el.checkVisibility()) continue;
                    const s=getComputedStyle(el);
                    const bg=bgOf(el.parentElement||el);
                    const fill=parse(s.backgroundColor);
                    const bord=parse(s.borderTopColor);
                    out.push({cls:(el.className||el.type).toString().slice(0,24),
                      checked:el.checked??el.getAttribute('aria-checked'),
                      fillRatio:fill&&fill.a>0?ratio(fill.a<1?over(fill,bg):fill,bg):null,
                      borderRatio:bord?ratio(bord.a<1?over(bord,bg):bord,bg):null,
                      accent:s.accentColor}); }
                  return out.slice(0,10); }""")
                print(f"[switch/check {feat}] {json.dumps(sw)[:800]}")
            # profile / more menu keyboard: open, arrows, Escape, focus return
            base.show(page, "home", 800)
            page.evaluate("() => document.activeElement?.blur()")
            for label, sel in [("notifications", '[aria-label="Notifications"]'),
                               ("profile", '.profile-btn,[aria-label*="profile" i],[aria-label*="account" i]')]:
                el = page.locator(sel).first
                if not el.count() or not el.is_visible():
                    print(f"[menu {label}] not found")
                    continue
                el.click()
                page.wait_for_timeout(600)
                menu = page.evaluate(r"""() => {
                  const m=[...document.querySelectorAll(
                    '[role="menu"],[role="dialog"],[role="listbox"],.dropdown,.popover')]
                    .find(e=>e.checkVisibility());
                  return m?{role:m.getAttribute('role'),
                    label:m.getAttribute('aria-label'),
                    labelledby:m.getAttribute('aria-labelledby'),
                    items:m.querySelectorAll('button,a,[role="menuitem"]').length,
                    focusIn:m.contains(document.activeElement),
                    focusName:(document.activeElement?.getAttribute('aria-label')
                      ||document.activeElement?.innerText||'').trim().slice(0,36),
                    text:(m.innerText||'').trim().slice(0,120)}:null; }""")
                print(f"[menu {label}] {json.dumps(menu)[:500]}")
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(250)
                print("   after ArrowDown focus:", page.evaluate(
                    "() => (document.activeElement?.getAttribute('aria-label')"
                    "||document.activeElement?.innerText||document.activeElement?.tagName)"
                    ".toString().trim().slice(0,44)"))
                page.keyboard.press("Escape")
                page.wait_for_timeout(400)
                print("   after Escape focus:", page.evaluate(
                    "() => (document.activeElement?.getAttribute('aria-label')"
                    "||document.activeElement?.innerText||document.activeElement?.tagName)"
                    ".toString().trim().slice(0,44)"))
            ctx.close()
            # auth structure at 320
            ctx = new_ctx(320, 640, touch=True)
            page = ctx.new_page()
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(900)
            print(f"[struct welcome] {json.dumps(page.evaluate(STRUCTURE))[:600]}")
            page.get_by_role("button", name="Begin").click()
            page.wait_for_timeout(600)
            print(f"[struct login] {json.dumps(page.evaluate(STRUCTURE))[:600]}")
            ctx.close()

        if not only or "words" in only:
            # plain-language jargon + empty states carrying their action
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            for feat in feats:
                base.show(page, feat, 700)
                m = page.evaluate(r"""() => {
                  const text=(document.querySelector('#toolViewBody')?.innerText||'');
                  const jargon={};
                  for(const w of ['endpoint','webhook','payload','token','API key',
                      'MCP','LLM','inference','embedding','vector','cron','JSON',
                      'YAML','regex','localhost','port ','daemon','runtime'])
                    { const n=(text.match(new RegExp(w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'))||[]).length;
                      if(n) jargon[w]=n; }
                  const empties=[...document.querySelectorAll(
                      '.sg-empty,.hub-empty,.analytics-empty,.memory-empty')]
                    .filter(e=>e.checkVisibility());
                  const noAction=empties.filter(e=>!e.querySelector('button,a'))
                    .map(e=>(e.innerText||'').trim().slice(0,60));
                  return {jargon, empties:empties.length, noAction}; }""")
                if m["jargon"] or m["noAction"]:
                    print(f"[words {feat}] jargon={m['jargon']} "
                          f"empties={m['empties']} noAction={m['noAction']}")
            ctx.close()

        if not only or "keys" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix11ui")
            page.wait_for_timeout(800)
            focus = ("() => (document.activeElement?.getAttribute('aria-label')"
                     "||document.activeElement?.innerText"
                     "||document.activeElement?.id"
                     "||document.activeElement?.tagName).toString().trim().slice(0,48)")
            # tab strip arrow journey (open tabs first)
            for feat in ["home", "settings", "work.calendar"]:
                base.show(page, feat, 600)
            tab = page.locator('[role="tab"]').first
            if tab.count():
                tab.focus()
                print("[keys tabstrip] start:", page.evaluate(focus))
                for k in ["ArrowRight", "ArrowRight", "ArrowLeft", "End", "Home"]:
                    page.keyboard.press(k)
                    page.wait_for_timeout(200)
                    print(f"   {k} ->", page.evaluate(focus))
            # command palette arrow + selected row outline
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Control+p")
            page.wait_for_timeout(700)
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(300)
            pal = page.evaluate(r"""() => {
              const sel=document.querySelector('.palette-item.selected');
              const input=document.querySelector('#paletteInput');
              return {selText:(sel?.innerText||'').trim().slice(0,44),
                selShadow:sel?getComputedStyle(sel).boxShadow:null,
                activedesc:input?.getAttribute('aria-activedescendant'),
                selId:sel?.id||null,
                tabbableItems:[...document.querySelectorAll('.palette-item')]
                  .filter(b=>b.tabIndex>=0).length,
                items:document.querySelectorAll('.palette-item').length}; }""")
            print(f"[keys palette] {pal}")
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            # model selector menu
            btn = page.locator('.model-selector-btn').first
            if btn.count() and btn.is_visible():
                btn.click()
                page.wait_for_timeout(700)
                menu = page.evaluate(r"""() => {
                  const m=[...document.querySelectorAll(
                    '[role="menu"],[role="listbox"],.model-dropdown')]
                    .find(e=>e.checkVisibility());
                  return m?{role:m.getAttribute('role'),
                    label:m.getAttribute('aria-label'),
                    options:m.querySelectorAll('[role="option"],[role="menuitem"],button').length,
                    focusIn:m.contains(document.activeElement)}:null; }""")
                print(f"[keys model-menu] {menu}")
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(250)
                print("   ArrowDown ->", page.evaluate(focus))
                page.keyboard.press("Escape")
                page.wait_for_timeout(400)
                print("   Escape ->", page.evaluate(focus))
            # slash menu in composer
            page.locator("#messageInput").click()
            page.keyboard.type("/")
            page.wait_for_timeout(700)
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(300)
            slash = page.evaluate(r"""() => {
              const menu=document.querySelector('.slash-menu:not(.hidden)');
              const ta=document.getElementById('messageInput');
              const items=menu?[...menu.querySelectorAll('.slash-item')]:[];
              return {open:!!menu, items:items.length,
                tabbable:items.filter(b=>b.tabIndex>=0).length,
                activeText:(menu?.querySelector('.slash-item.active')?.innerText||'')
                  .trim().slice(0,44),
                activedesc:ta?.getAttribute('aria-activedescendant'),
                controls:ta?.getAttribute('aria-controls')}; }""")
            print(f"[keys slash] {slash}")
            page.keyboard.press("Escape")
            page.evaluate("() => { const ta=document.getElementById('messageInput');"
                          " ta.value=''; ta.dispatchEvent(new Event('input',{bubbles:true})); }")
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
    scratch = Path(os.environ.get("F11_SCRATCH", "/dev/shm/sangam-fix11ui"))
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-fix11u-", dir=scratch) as tmp:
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
