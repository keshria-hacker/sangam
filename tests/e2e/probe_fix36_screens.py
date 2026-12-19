"""FIX36-C probe: screens/content/buttons/a11y, new angles vs fix35.
Angles: coarse target WIDTH+spacing (fix35 height only), focusable
inside aria-hidden/inert-hidden, svg exposure, _blank link safety/
warning, raw ISO/epoch/undefined/large-number content, identity
autocomplete, aria-current on active nav, dialog semantics+focus,
live-region misuse, list semantics, vertical truncation w/o title,
landscape-phone (844x390) spill/menus, landmarks/skip-link/auth.
Run: TMPDIR=/dev/shm/fix36c ~/workspace/sangam/.venv-linux/bin/python \
  -u tests/e2e/probe_fix36_screens.py
Env: F36_MODE=tools|landscape|dialogs|chrome|verify F36_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F36_SHOTS", "/dev/shm/fix36c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   if(!(el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')))return false;
   for(let n=el;n;n=n.parentElement){const cs=getComputedStyle(n);
     if(cs.opacity==='0'||cs.visibility==='hidden')return false;}
   return r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth;
   }catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,44);
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)
   ?root:document.body;
 const out={};
 const coarse=matchMedia('(pointer:coarse)').matches;
 // target width (coarse): halo-aware horizontal hit test
 if(coarse){const narrow=[];
  for(const e of scope.querySelectorAll(
    'button,a[href],select,[role=button],[role=tab],[role=switch],summary')){
   if(!vis(e)||e.disabled)continue;
   const r=e.getBoundingClientRect(); if(r.width>=44)continue;
   if(e.tagName==='A'&&e.parentElement&&
      /^(P|LI|SPAN|TD|SMALL|DIV)$/.test(e.parentElement.tagName)&&
      (e.parentElement.innerText||'').trim().length>(e.innerText||'').trim().length+12)
     continue;
   const cy=r.top+r.height/2;
   const hit=x=>{const t=document.elementFromPoint(x,cy);
     return t&&(t===e||e.contains(t));};
   if(hit(r.left-4)&&hit(r.right+4)&&r.width>=28)continue;
   narrow.push(e.tagName+' "'+nm(e).slice(0,24)+'" '+Math.round(r.width)+'x'
     +Math.round(r.height)+' '+(e.className||'').toString().slice(0,30)
     +' in '+(e.parentElement?(e.parentElement.className||'')
       .toString().slice(0,34):''));
   if(narrow.length>8)break;}
  if(narrow.length)out.narrow44=[...new Set(narrow)];}
 // focusable inside aria-hidden (keyboard reaches invisible-to-AT)
 const fh=[];
 for(const e of document.querySelectorAll('[aria-hidden="true"]')){
   for(const f of e.querySelectorAll(
     'button,a[href],input,select,textarea,[tabindex]')){
     if(f.tabIndex>=0&&!f.disabled&&f.checkVisibility())
       fh.push('"'+nm(f).slice(0,24)+'" in .'+(e.className||'')
         .toString().slice(0,26));}
   if(fh.length>6)break;}
 if(fh.length)out.focusInAriaHidden=[...new Set(fh)].slice(0,7);
 // svg exposed to AT without name (decorative should be aria-hidden)
 const svg=[];
 for(const e of scope.querySelectorAll('svg')){
   if(e.getAttribute('aria-hidden')==='true')continue;
   if(e.closest('[aria-hidden="true"]'))continue;
   const r=e.getBoundingClientRect();
   if(!(r.width>0&&e.checkVisibility()))continue;
   const named=e.getAttribute('aria-label')||e.querySelector('title');
   if(!named)svg.push('svg.'+(e.className.baseVal||'').toString().slice(0,26)
     +' in '+(e.parentElement?e.parentElement.tagName+'.'
     +(e.parentElement.className||'').toString().slice(0,24):''));
   if(svg.length>6)break;}
 if(svg.length)out.svgExposed=[...new Set(svg)];
 // links: _blank safety + warning, dead hrefs
 const links=[];
 for(const e of scope.querySelectorAll('a[href]')){
   if(!vis(e))continue; const href=e.getAttribute('href')||'';
   if(href==='#'||href.startsWith('javascript:'))
     links.push('dead href "'+nm(e).slice(0,24)+'" '+href.slice(0,20));
   if(e.target==='_blank'){
     const rel=e.rel||'';
     if(!/noopener|noreferrer/.test(rel))
       links.push('_blank no rel "'+nm(e).slice(0,24)+'"');
     if(!/new (tab|window)|opens/i.test(nm(e)+' '+(e.title||'')))
       links.push('_blank no warning "'+nm(e).slice(0,28)+'"');}
   if(links.length>7)break;}
 if(links.length)out.links=[...new Set(links)];
 // raw / unformatted content
 const text=(scope.innerText||''); const raw=[];
 for(const [re,label] of [
   [/\b20\d\d-\d\d-\d\dT\d\d:\d\d/,'ISO datetime'],
   [/\b20\d\d-\d\d-\d\d\b/,'ISO date'],
   [/\b(undefined|null|NaN|\[object Object\])\b/,'raw value'],
   [/\b\d{6,}\b/,'big number no commas'],
   [/\b\d{4,} (bytes|B)\b/,'raw bytes'],
   [/\b1[5-9]\d{11}\b/,'epoch ms'],
   [/\b[A-Za-z]+_[A-Za-z_]+\b/,'snake_case'],
   [/\b[a-z]+[A-Z][a-zA-Z]+\b/,'camelCase']]){
   const m=text.match(re);
   if(m)raw.push(label+': ...'+text.slice(Math.max(0,m.index-28),
     m.index+38).replace(/\s+/g,' ')+'...');}
 if(raw.length)out.rawContent=raw;
 // identity autocomplete
 const ac=[];
 for(const e of scope.querySelectorAll('input')){
   if(!vis(e))continue;
   const hint=((e.name||'')+' '+(e.id||'')+' '+(e.placeholder||'')+' '
     +(e.getAttribute('aria-label')||'')).toLowerCase();
   const type=(e.getAttribute('type')||'text').toLowerCase();
   let want=null;
   if(type==='email'||/\be-?mail\b/.test(hint))want='email';
   else if(type==='tel'||/\bphone\b/.test(hint))want='tel';
   else if(type==='password')want='password(any)';
   else if(/user ?name/.test(hint))want='username';
   else if(/display name|full name|your name/.test(hint))want='name';
   if(want&&!e.getAttribute('autocomplete'))
     ac.push('"'+nm(e).slice(0,26)+'" type='+type+' want '+want);
   if(ac.length>6)break;}
 if(ac.length)out.autocomplete=ac;
 // active nav/tab without aria-current/selected
 const cur=[];
 for(const e of scope.querySelectorAll(
   '[class*="active"],[class*="selected"],[class*="current"]')){
   if(!vis(e))continue;
   if(!/^(BUTTON|A)$/.test(e.tagName)&&e.getAttribute('role')!=='tab')
     continue;
   if(e.hasAttribute('aria-current')||e.hasAttribute('aria-selected')
      ||e.hasAttribute('aria-pressed'))continue;
   cur.push('"'+nm(e).slice(0,26)+'" .'+(e.className||'')
     .toString().slice(0,36));
   if(cur.length>6)break;}
 if(cur.length)out.activeNoAria=[...new Set(cur)];
 // dialogs visible
 const dlg=[];
 for(const e of document.querySelectorAll(
   '[role=dialog],[role=alertdialog],dialog,.modal,[class*="modal"],[class*="dialog"]')){
   if(!vis(e))continue;
   const role=e.getAttribute('role')||e.tagName.toLowerCase();
   const label=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby');
   dlg.push(role+' .'+(e.className||'').toString().slice(0,30)
     +' modal='+e.getAttribute('aria-modal')+' label='+(label?'y':'NONE')
     +' focusInside='+e.contains(document.activeElement));
   if(dlg.length>5)break;}
 if(dlg.length)out.dialogs=[...new Set(dlg)];
 // live regions: assertive misuse, empty alerts visible
 const live=[];
 for(const e of scope.querySelectorAll('[aria-live="assertive"]'))
   if(vis(e))live.push('assertive "'+nm(e).slice(0,30)+'"');
 for(const e of scope.querySelectorAll('[role=alert]'))
   if(vis(e)&&!(e.innerText||'').trim())live.push('empty visible alert');
 if(live.length)out.live=live.slice(0,6);
 // list semantics
 const lists=[];
 for(const e of scope.querySelectorAll('ul,ol,[role=list]')){
   if(!vis(e))continue;
   for(const c of e.children){
     if(c.tagName!=='LI'&&c.getAttribute('role')!=='listitem'
        &&c.tagName!=='SCRIPT'&&c.tagName!=='TEMPLATE')
       lists.push(e.tagName+' child '+c.tagName+'.'
         +(c.className||'').toString().slice(0,24));}
   if(lists.length>5)break;}
 if(lists.length)out.listSemantics=[...new Set(lists)];
 // vertical truncation without title (clamped leaf text)
 const vt=[];
 for(const e of scope.querySelectorAll('p,span,div,li,td,h3,h4')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<30)continue;
   const s=getComputedStyle(e);
   if(e.scrollHeight>e.clientHeight+4
      &&['hidden','clip'].includes(s.overflowY)
      &&!e.title&&!e.getAttribute('aria-label')){
     vt.push('"'+t.slice(0,36)+'" sh'+e.scrollHeight+'/ch'+e.clientHeight
       +' clamp='+s.webkitLineClamp);
     if(vt.length>5)break;}}
 if(vt.length)out.vertTrunc=[...new Set(vt)];
 // spill
 const spill=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,sc=false;
   while(n&&n!==scope){if(['auto','scroll'].includes(
     getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
   if(sc)continue;
   spill.push((nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,24))
     +' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>5)break;}
 if(spill.length)out.spill=spill;
 out._title=document.title;
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items()
            if v not in ([], 0, None, "") and not k.startswith("_")}
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix36scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F36_MODE", "tools")
    only = os.environ.get("F36_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            return c
        if mode in ("chrome", "verify"):
            # unauth welcome/login landmarks + autocomplete
            for w, h in [(1440, 900), (390, 844)]:
                c = ctx(w, h, has_touch=w < 500, is_mobile=w < 500)
                p = c.new_page(); p.set_default_timeout(9000)
                p.goto(furl, wait_until="domcontentloaded", timeout=60000)
                p.wait_for_timeout(1600)
                print(f"\nCHROME{w} welcome", p.evaluate(r"""() => ({
                  lang:document.documentElement.lang, title:document.title,
                  landmarks:[...document.querySelectorAll(
                    'main,nav,header,footer,aside,[role=main],[role=navigation]')]
                    .filter(e=>e.checkVisibility()).map(e=>e.tagName
                    +':'+(e.getAttribute('aria-label')||'')),
                  h1:[...document.querySelectorAll('h1')]
                    .filter(e=>e.checkVisibility())
                    .map(e=>e.innerText.trim().slice(0,40)),
                  skip:(()=>{const s=document.querySelector('.skip-link');
                    return s?{href:s.getAttribute('href'),
                      inert:s.hasAttribute('inert'),
                      tab:s.tabIndex}:null;})()})"""), flush=True)
                try:
                    p.get_by_role("button", name="Begin").click()
                    p.wait_for_timeout(700)
                except Exception:
                    pass
                print(f"CHROME{w} login", p.evaluate(r"""() => {
                  const f=id=>{const e=document.getElementById(id);
                    return e?{type:e.type,ac:e.getAttribute('autocomplete'),
                      name:e.name||null,required:e.required,
                      label:!!document.querySelector(
                        `label[for="${id}"]`)||!!e.closest('label'),
                      aria:e.getAttribute('aria-label')}:null;};
                  return {user:f('authUsername'),pass:f('authPassword'),
                    form:document.querySelector('#authForm')?.tagName||null,
                    skip:(()=>{const s=document.querySelector('.skip-link');
                      return s?{inert:s.hasAttribute('inert')}:null;})()};}"""),
                      flush=True)
                # keyboard: first Tab from top should hit skip link
                p.evaluate("()=>{document.activeElement?.blur();}")
                p.keyboard.press("Tab"); p.wait_for_timeout(300)
                print(f"CHROME{w} firstTab", p.evaluate(
                    "()=>{const e=document.activeElement;return "
                    "(e.className||e.id||e.tagName)+' '+(e.innerText||'')"
                    ".trim().slice(0,40);}"), flush=True)
                show(f"CHROME{w} login audit", p.evaluate(AUDIT))
                c.close()
            # authed chrome: landmarks, aria-current on tabs/sidebar
            c = ctx(1440, 900); p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix36scr"); p.wait_for_timeout(900)
            print("\nCHROME authed", p.evaluate(r"""() => ({
              landmarks:[...document.querySelectorAll(
                'main,nav,header,footer,aside,[role=main],[role=navigation],[role=banner],[role=complementary]')]
                .filter(e=>e.checkVisibility()).map(e=>e.tagName
                +':'+(e.getAttribute('aria-label')||e.id||'')),
              ariaCurrent:[...document.querySelectorAll('[aria-current]')]
                .filter(e=>e.checkVisibility()).map(e=>
                (e.innerText||'').trim().slice(0,24)+'='+e.getAttribute('aria-current')),
              tabs:[...document.querySelectorAll('#tabBar [role=tab],#tabBar button')]
                .filter(e=>e.checkVisibility()).slice(0,8).map(e=>({
                  t:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,24),
                  sel:e.getAttribute('aria-selected'),
                  cur:e.getAttribute('aria-current'),
                  cls:(e.className||'').toString().slice(0,36)})),
              skip:(()=>{const s=document.querySelector('.skip-link');
                return s?{inert:s.hasAttribute('inert'),
                  href:s.getAttribute('href')}:null;})()})"""), flush=True)
            show("CHROME authed audit", p.evaluate(AUDIT))
            c.close()
        if mode in ("tools", "verify"):
            for w, h, touch in [(390, 844, True), (1440, 900, False)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix36scr")
                show(f"W{w} chrome", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(650)
                            r = p.evaluate(AUDIT)
                            show(f"W{w} {tool} [{r.get('_title','')[:34]}]", r)
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("landscape", "verify"):
            for w, h in [(844, 390), (700, 360)]:
                c = ctx(w, h, has_touch=True, is_mobile=True)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix36scr"); p.wait_for_timeout(900)
                print(f"\nLAND{w}x{h} composer", p.evaluate(r"""() => {
                  const q=s=>document.querySelector(s);
                  const box=e=>{if(!e||!e.checkVisibility())return null;
                    const r=e.getBoundingClientRect();
                    return {w:Math.round(r.width),h:Math.round(r.height),
                      x:Math.round(r.x),y:Math.round(r.y),
                      bottom:Math.round(r.bottom)};};
                  return {composer:box(q('#composer')),
                    input:box(q('#messageInput')),
                    sidebar:box(q('#sidebar')),
                    topbar:box(q('.mobile-topbar')),
                    tabbar:box(q('#tabBar')),
                    overflow:document.documentElement.scrollWidth-innerWidth,
                    coarse:matchMedia('(pointer:coarse)').matches};}"""),
                      flush=True)
                show(f"LAND{w} chrome", p.evaluate(AUDIT))
                for name, opener in [("more", "#composerMoreBtn"),
                                     ("model", "#modelSelectorBtn")]:
                    try:
                        p.locator(opener).first.click(); p.wait_for_timeout(800)
                        print(f"LAND{w} {name}", p.evaluate(r"""() => {
                          const els=[...document.querySelectorAll(
                            '#composerMore,#modelDropdown')]
                            .filter(e=>e.checkVisibility());
                          return els.map(e=>{const r=e.getBoundingClientRect();
                            return {id:e.id,w:Math.round(r.width),
                              h:Math.round(r.height),x:Math.round(r.x),
                              y:Math.round(r.y),bottom:Math.round(r.bottom),
                              scrollable:e.scrollHeight>e.clientHeight+2,
                              overflowY:getComputedStyle(e).overflowY};});}"""),
                              flush=True)
                        show(f"LAND{w} {name}-open", p.evaluate(AUDIT))
                        p.screenshot(path=str(SHOTS / f"land-{w}-{name}.png"))
                        p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    except Exception as e:
                        print(f"LAND{w} {name} err", str(e)[:120], flush=True)
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(600)
                            show(f"LAND{w} {tool}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("land err", w, tool, str(e)[:130], flush=True)
                print(f"LAND{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("dialogs", "verify"):
            plans = [
                ("work.calendar", "New event"),
                ("work.automations", "New automation"),
                ("create.documents", "New blank"),
                ("library.templates", "New prompt"),
                ("work.workflows", "New workflow"),
                ("work.email", "Compose"),
            ]
            for w, h in [(1440, 900), (390, 844)]:
                c = ctx(w, h, has_touch=w < 500, is_mobile=w < 500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix36scr")
                for tool, name in plans:
                    if only and tool not in only.split(","): continue
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(700)
                        ok = p.evaluate(r"""(n)=>{const r=document
                          .querySelector('#toolViewBody');
                          const els=[...r.querySelectorAll(
                            'button,a[href],[role=button]')]
                            .filter(e=>e.checkVisibility()
                              &&(e.innerText||'').trim()
                              .replace(/\s+/g,' ').startsWith(n));
                          if(!els.length)return false;
                          els[0].focus(); els[0].click(); return true;}""",
                                          name)
                        p.wait_for_timeout(1400)
                        print(f"DLG{w} {tool} click {name!r} ok={ok} focus=",
                              p.evaluate(r"""()=>{const e=document.activeElement;
                                return e.tagName+'.'+(e.className||'')
                                  .toString().slice(0,30)+' "'
                                  +(e.getAttribute('aria-label')||e.innerText
                                    ||e.placeholder||'').trim()
                                    .replace(/\s+/g,' ').slice(0,34)+'"';}"""),
                              flush=True)
                        show(f"DLG{w} {tool}:{name}", p.evaluate(AUDIT))
                        # Tab walk: does focus stay in an open dialog?
                        stops = []
                        for _ in range(14):
                            p.keyboard.press("Tab"); p.wait_for_timeout(110)
                            stops.append(p.evaluate(r"""()=>{
                              const e=document.activeElement;
                              const d=e.closest('[role=dialog],'
                                +'[role=alertdialog],.modal,[class*=modal]');
                              return (d?'IN ':'OUT ')+e.tagName+' "'
                                +(e.getAttribute('aria-label')||e.innerText
                                  ||e.placeholder||'').trim()
                                  .replace(/\s+/g,' ').slice(0,26)+'"';}"""))
                        print(f"DLG{w} {tool} tabwalk", stops, flush=True)
                        p.keyboard.press("Escape"); p.wait_for_timeout(450)
                        print(f"DLG{w} {tool} afterEscape focus=",
                              p.evaluate(r"""()=>{const e=document.activeElement;
                                return e.tagName+' "'
                                  +(e.getAttribute('aria-label')||e.innerText
                                    ||'').trim().replace(/\s+/g,' ')
                                    .slice(0,34)+'"';}"""), flush=True)
                    except Exception as e:
                        print("dlg err", w, tool, str(e)[:140], flush=True)
                # settings dialog semantics
                try:
                    p.keyboard.press("Control+,"); p.wait_for_timeout(1400)
                    show(f"DLG{w} settings", p.evaluate(AUDIT))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                except Exception as e:
                    print(f"DLG{w} settings err", str(e)[:120], flush=True)
                print(f"DLG{w} pageerrors", errs[:3], flush=True); c.close()
        if mode in ("settings",):
            for w, h in [(390, 844), (1440, 900)]:
                c = ctx(w, h, has_touch=w < 500, is_mobile=w < 500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix36scr"); p.wait_for_timeout(800)
                p.keyboard.press("Control+,"); p.wait_for_timeout(1600)
                cats = p.evaluate(r"""()=>[...document.querySelectorAll(
                  '#spCats button')].filter(e=>e.checkVisibility())
                  .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ')
                  .slice(0,30))""")
                print(f"\nSET{w} cats={cats}", flush=True)
                for cat in cats:
                    p.evaluate(r"""(n)=>{const els=[...document
                      .querySelectorAll('#spCats button')]
                      .filter(e=>e.checkVisibility()&&(e.innerText||'')
                      .trim().replace(/\s+/g,' ').startsWith(n));
                      els[0]?.click();}""", cat)
                    p.wait_for_timeout(800)
                    # audit whole body: settings is an overlay page
                    show(f"SET{w} {cat}", p.evaluate(
                        AUDIT.replace("const root=document.querySelector"
                                      "('#toolViewBody');",
                                      "const root=null;")))
                print(f"SET{w} pageerrors", errs[:3], flush=True); c.close()
        if mode in ("detail",):
            c = ctx(390, 844, has_touch=True, is_mobile=True)
            p = c.new_page(); p.set_default_timeout(9000)
            errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:160]))
            login(p, furl, "fix36scr")
            for tool in (only.split(",") if only else
                         ("settings.models", "work.calendar",
                          "create.diagrams", "library.extensions")):
                if not open_tool(p, tool): continue
                p.wait_for_timeout(2600)
                print(f"\nDETAIL {tool}", p.evaluate(r"""() => {
                  const autos=[...document.querySelectorAll(
                      'button,select,input,a[href]')]
                    .filter(e=>{const r=e.getBoundingClientRect();
                      return e.checkVisibility()&&r.width>0&&r.width<44;})
                    .map(e=>{const r=e.getBoundingClientRect();
                      return {tag:e.tagName,
                        t:(e.innerText||e.value||e.getAttribute('aria-label')
                          ||'').trim().replace(/\s+/g,' ').slice(0,36),
                        w:Math.round(r.width),h:Math.round(r.height),
                        x:Math.round(r.x),y:Math.round(r.y),
                        cls:(e.className||'').toString().slice(0,40),
                        parent:e.parentElement.tagName+'.'
                          +(e.parentElement.className||'').toString().slice(0,50),
                        gp:e.parentElement.parentElement.tagName+'.'
                          +(e.parentElement.parentElement.className||'')
                            .toString().slice(0,50),
                        pressed:e.getAttribute('aria-pressed'),
                        inTool:!!e.closest('#toolViewBody')};});
                  if(autos.length)console.log('autos',autos);
                  window.__autos=autos;
                  const root=document.querySelector('#toolViewBody');
                  const small=[...root.querySelectorAll('button')]
                    .filter(e=>e.checkVisibility()).map(e=>{
                      const r=e.getBoundingClientRect();
                      return {t:(e.innerText||e.getAttribute('aria-label')
                          ||'').trim().replace(/\s+/g,' ').slice(0,30),
                        w:Math.round(r.width),h:Math.round(r.height),
                        cls:(e.className||'').toString().slice(0,40),
                        parent:e.parentElement.tagName+'.'
                          +(e.parentElement.className||'').toString().slice(0,40),
                        gp:e.parentElement.parentElement
                          ?e.parentElement.parentElement.tagName+'.'
                          +(e.parentElement.parentElement.className||'')
                            .toString().slice(0,40):''};})
                    .filter(x=>x.w<44||x.h<44);
                  const svgs=[...root.querySelectorAll('svg')]
                    .filter(e=>e.checkVisibility()
                      &&e.getAttribute('aria-hidden')!=='true')
                    .map(e=>({parent:e.parentElement.tagName+'.'
                        +(e.parentElement.className||'').toString().slice(0,36),
                      parentRole:e.parentElement.getAttribute('role'),
                      parentLabel:e.parentElement.getAttribute('aria-label'),
                      role:e.getAttribute('role'),
                      label:e.getAttribute('aria-label'),
                      title:!!e.querySelector('title'),
                      focusable:e.getAttribute('focusable')}));
                  const raw=[...root.querySelectorAll('*')]
                    .filter(e=>!e.children.length
                      &&/tool:[a-z_]+/.test(e.innerText||''))
                    .slice(0,4).map(e=>({t:e.innerText.trim().slice(0,80),
                      cls:(e.className||'').toString().slice(0,40),
                      parent:e.parentElement.tagName+'.'
                        +(e.parentElement.className||'').toString().slice(0,40)}));
                  return {autos:window.__autos,small:small.slice(0,14),
                    svgs:svgs.slice(0,4),raw};
                }"""), "errs", errs, flush=True)
                errs.clear()
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
