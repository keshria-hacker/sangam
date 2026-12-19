"""FIX30-D probe: dark/oled/contrast+accent contrast, 44px targets,
keyboard journeys (welcome/login/sidebar/tabs/dialogs), WCAG text-spacing,
jargon census. Non-chat surfaces.
Run: TMPDIR=/dev/shm/s30d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix30_screens.py
Env: F30_MODE=themes|targets|keys|spacing|jargon|verify  F30_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F30_SHOTS", "/dev/shm/s30d/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

# contrast incl placeholder + non-text (input border, icon-only btn glyph colour)
CONTRAST = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const parse=s=>{const m=(s||'').match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return {c:p,a:p.length>3?p[3]:1};};
 const blend=(fg,bg)=>fg.c.map((v,i)=>v*fg.a+bg[i]*(1-fg.a));
 const effBg=e=>{let n=e;while(n){const b=parse(getComputedStyle(n).backgroundColor);
   if(b&&b.a>0.85)return b.c;n=n.parentElement;}return [255,255,255];};
 const ratio=(fg,bg)=>{const L1=lum(fg),L2=lum(bg);
   return (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);};
 const root=document.querySelector('#toolViewBody')||document.body;
 const low=[],ph=[],borders=[];
 for(const e of root.querySelectorAll('p,span,li,td,label,button,a,small,h2,h3,h4,div,summary,option')){
   if(!vis(e)||e.children.length)continue;
   if(e.closest('.poster-layer,.poster-stage'))continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   if(e.closest('[disabled],[aria-disabled="true"]'))continue;
   const s=getComputedStyle(e),fg=parse(s.color); if(!fg)continue;
   const bg=effBg(e),r=ratio(blend(fg,bg),bg);
   const fs=parseFloat(s.fontSize),bold=+s.fontWeight>=700;
   const need=(fs>=24||(fs>=18.66&&bold))?3:4.5;
   if(r<need)low.push({t:t.slice(0,34),r:Math.round(r*100)/100,fs,
     fg:s.color,bg:'rgb('+bg.join(',')+')',
     cls:(e.className||'').toString().slice(0,34)});
   if(low.length>14)break;
 }
 for(const e of root.querySelectorAll('input[placeholder],textarea[placeholder]')){
   if(!vis(e)||e.disabled)continue;
   const s=getComputedStyle(e,'::placeholder'),fg=parse(s.color);
   if(!fg)continue;
   const bg=effBg(e),r=ratio(blend(fg,bg),bg);
   if(r<4.5)ph.push({t:e.placeholder.slice(0,34),r:Math.round(r*100)/100,
     fg:s.color,bg:'rgb('+bg.join(',')+')'});
   if(ph.length>8)break;
 }
 for(const e of root.querySelectorAll('input,select,textarea')){
   if(!vis(e)||e.disabled)continue;
   const type=(e.getAttribute('type')||'').toLowerCase();
   if(['hidden','checkbox','radio','range','color','file'].includes(type))continue;
   const s=getComputedStyle(e);
   const bw=parseFloat(s.borderTopWidth);
   if(!bw)continue;
   const bc=parse(s.borderTopColor); if(!bc||bc.a<0.1)continue;
   // border sits against the page ground behind the control
   const bg=effBg(e.parentElement||e),r=ratio(blend(bc,bg),bg);
   if(r<3)borders.push({t:(e.getAttribute('aria-label')||e.placeholder||e.id||type).slice(0,30),
     r:Math.round(r*100)/100,bc:s.borderTopColor,bg:'rgb('+bg.join(',')+')'});
   if(borders.length>8)break;
 }
 return {theme:document.documentElement.dataset.theme,
   hc:document.documentElement.hasAttribute('data-high-contrast'),
   accent:document.documentElement.dataset.accent||'',
   overflow:document.documentElement.scrollWidth-innerWidth,
   low,ph,borders};
}"""

TARGETS = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only');}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,36);
 const root=document.body;
 const small={},tiny={};
 for(const e of root.querySelectorAll(
   'button,input,select,textarea,a[href],summary,[role=button],[role=tab],[role=switch],[role=checkbox]')){
   if(!vis(e)||e.closest('svg'))continue;
   const type=(e.getAttribute('type')||'').toLowerCase();
   if(['hidden'].includes(type))continue;
   // inline prose links exempt (WCAG target-size exception)
   if(e.tagName==='A'&&getComputedStyle(e).display==='inline')continue;
   const r=e.getBoundingClientRect();
   const key=(e.className||'').toString().split(/\s+/).slice(0,2).join('.')
     ||e.tagName.toLowerCase();
   const rec={n:nm(e),w:Math.round(r.width),h:Math.round(r.height),cls:key,
     inTool:!!e.closest('#toolViewBody')};
   if(r.height<44||r.width<44){
     if(!small[key]||r.height<small[key].h)small[key]=rec;}
   if(r.height<24||r.width<24){
     if(!tiny[key]||r.height<tiny[key].h)tiny[key]=rec;}
 }
 return {small:Object.values(small).sort((a,b)=>a.h-b.h).slice(0,26),
         tiny:Object.values(tiny).sort((a,b)=>a.h-b.h).slice(0,16)};
}"""

JARGON = r"""() => {
 const root=document.querySelector('#toolViewBody')||document.body;
 const words=['token','runtime','cron','endpoint','payload','webhook','stderr',
   'stdout','regex','boolean','null','undefined','NaN','localhost','127.0.0.1',
   'JSON','YAML','env var','environment variable','daemon','socket','mutex',
   'idempotent','webhook','MCP server','tool call','system prompt','embedding',
   'vector','chunk','inference','quantiz','GGUF','checkpoint','fine-tun'];
 const text=(root.innerText||'');
 const hits=[];
 for(const w of words){
   const re=new RegExp('[^.\\n]{0,60}\\b'+w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'\\b[^.\\n]{0,60}','i');
   const m=text.match(re);
   if(m)hits.push(w+': '+m[0].replace(/\s+/g,' ').trim().slice(0,110));
 }
 return hits;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def set_theme(p, theme, accent=None, hc=False):
    p.evaluate("""([t,a,hc])=>{const r=document.documentElement;
      r.dataset.theme=t; if(a)r.dataset.accent=a;
      r.toggleAttribute('data-high-contrast',hc);}""", [theme, accent, hc])
    p.wait_for_timeout(350)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix30scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F30_MODE", "themes")
    only = os.environ.get("F30_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            return c
        if mode == "themes":
            all_themes = [("dark", None, False), ("oled", None, False),
                                      ("dark", None, True), ("light", "blue", False),
                                      ("dark", "blue", False), ("dark", "teal", False),
                                      ("dark", "amber", False), ("light", None, False)]
            want = os.environ.get("F30_THEMES", "")
            for theme, accent, hc in [t for t in all_themes
                    if not want or (t[0]+("/hc" if t[2] else "")+("/"+t[1] if t[1] else "")) in want.split(",")]:
                c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix30scr")
                set_theme(p, theme, accent, hc)
                tag = f"{theme}{'/hc' if hc else ''}{'/'+accent if accent else ''}"
                show(tag + " shell", p.evaluate(CONTRAST))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            set_theme(p, theme, accent, hc)
                            show(tag + " " + tool, p.evaluate(CONTRAST))
                    except Exception as e:
                        print("theme err", tag, tool, str(e)[:130], flush=True)
                c.close()
        elif mode == "targets":
            for w, h in [(1440, 900), (390, 844)]:
                c = ctx(w, h); p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix30scr")
                show(f"TARGETS{w} shell", p.evaluate(TARGETS))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            show(f"TARGETS{w} " + tool, p.evaluate(TARGETS))
                    except Exception as e:
                        print("tgt err", tool, str(e)[:130], flush=True)
                c.close()
        elif mode == "jargon":
            c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
            login(p, furl, "fix30scr")
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        hits = p.evaluate(JARGON)
                        if hits:
                            print(f"\nJARGON {tool}")
                            for x in hits: print("  ", x)
                except Exception as e:
                    print("jargon err", tool, str(e)[:130], flush=True)
            c.close()
        elif mode == "spacing":
            c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
            login(p, furl, "fix30scr")
            css = ("*{line-height:1.5!important;letter-spacing:.12em!important;"
                   "word-spacing:.16em!important}"
                   "p{margin-bottom:2em!important}")
            for tool in tools:
                try:
                    if not open_tool(p, tool): continue
                    p.add_style_tag(content=css); p.wait_for_timeout(400)
                    r = p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      const clip=[];
                      for(const e of root.querySelectorAll('button,a,span,div,p,li,label,h3,h4')){
                        if(!e.checkVisibility()||e.children.length>2)continue;
                        const s=getComputedStyle(e);
                        if(e.scrollHeight>e.clientHeight+4
                           &&['hidden','clip'].includes(s.overflowY)
                           &&(e.innerText||'').trim().length>4){
                          clip.push((e.innerText||'').trim().replace(/\s+/g,' ').slice(0,40)
                            +' sh'+e.scrollHeight+'/ch'+e.clientHeight);
                          if(clip.length>6)break;}}
                      return {overflow:document.documentElement.scrollWidth-innerWidth,
                        rootOverflow:root.scrollWidth-root.clientWidth,clip};}""")
                    show("SPACING " + tool, r)
                    p.evaluate("()=>{document.querySelectorAll('style').forEach(s=>{"
                               "if(s.textContent.includes('letter-spacing:.12em'))s.remove();})}")
                except Exception as e:
                    print("spacing err", tool, str(e)[:130], flush=True)
            c.close()
        elif mode == "keys":
            c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
            errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
            # welcome keyboard: tab sequence + focus visibility
            seq = []
            for _ in range(10):
                p.keyboard.press("Tab"); p.wait_for_timeout(160)
                seq.append(p.evaluate(r"""()=>{const e=document.activeElement;
                  if(!e||e===document.body)return 'body';
                  const s=getComputedStyle(e);
                  return e.tagName.toLowerCase()+'#'+(e.id||'')
                    +' "'+(e.getAttribute('aria-label')||e.innerText||'').trim().replace(/\s+/g,' ').slice(0,30)+'"'
                    +' outline:'+s.outlineStyle+'/'+s.outlineWidth
                    +' shadow:'+(s.boxShadow==='none'?'none':'yes');}"""))
            print("WELCOME tab seq:"); [print("  ", s) for s in seq]
            # login: wrong password error announcement + focus
            try: p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(500)
            except Exception as e: print("begin err", str(e)[:120])
            print("LOGIN focus after Begin:", p.evaluate(
                "()=>document.activeElement.id||document.activeElement.tagName"))
            p.locator("#authUsername").fill("fix30scr")
            p.locator("#authPassword").fill("Wrong-Password-999")
            p.locator("#authSubmit").click(); p.wait_for_timeout(1800)
            print("LOGIN wrong-pw:", p.evaluate(r"""()=>{
              const live=[...document.querySelectorAll('[aria-live],[role=alert],[role=status]')]
                .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
                .map(e=>e.getAttribute('role')+'/'+e.getAttribute('aria-live')
                  +': '+(e.innerText||'').trim().slice(0,90));
              const err=[...document.querySelectorAll('*')]
                .filter(e=>e.checkVisibility()&&!e.children.length
                  &&/incorrect|wrong|invalid|not match|failed/i.test(e.innerText||''))
                .map(e=>(e.innerText||'').trim().slice(0,90)).slice(0,4);
              return {focus:document.activeElement.id||document.activeElement.tagName,
                live,err,
                pwDescribedby:document.querySelector('#authPassword')?.getAttribute('aria-describedby'),
                pwInvalid:document.querySelector('#authPassword')?.getAttribute('aria-invalid')};}"""))
            # empty submit (native validation?)
            p.locator("#authUsername").fill(""); p.locator("#authPassword").fill("")
            p.locator("#authSubmit").click(); p.wait_for_timeout(700)
            print("LOGIN empty:", p.evaluate(r"""()=>({
              focus:document.activeElement.id||document.activeElement.tagName,
              userValid:document.querySelector('#authUsername')?.validity?.valid,
              userMsg:document.querySelector('#authUsername')?.validationMessage})"""))
            login(p, furl, "fix30scr")
            # shell tab sequence (sidebar/tabs): first 24 stops
            p.evaluate("()=>{document.body.focus();}")
            seq = []
            for _ in range(24):
                p.keyboard.press("Tab"); p.wait_for_timeout(110)
                seq.append(p.evaluate(r"""()=>{const e=document.activeElement;
                  if(!e||e===document.body)return 'body';
                  const s=getComputedStyle(e),r=e.getBoundingClientRect();
                  return (e.getAttribute('aria-label')||e.innerText||e.placeholder||e.id||e.tagName)
                    .toString().trim().replace(/\s+/g,' ').slice(0,32)
                    +' ['+(e.className||'').toString().slice(0,26)+']'
                    +' '+Math.round(r.width)+'x'+Math.round(r.height)
                    +' vis:'+e.checkVisibility()
                    +' outline:'+s.outlineStyle+'/'+s.outlineWidth
                    +' shadow:'+(s.boxShadow==='none'?'none':'yes');}"""))
            print("SHELL tab seq:"); [print("  ", s) for s in seq]
            # tab bar semantics + arrows
            print("TABBAR:", p.evaluate(r"""()=>{
              const tabs=[...document.querySelectorAll('[role=tab],.tab-item,[data-tab-id]')]
                .filter(e=>e.checkVisibility());
              return tabs.slice(0,8).map(e=>({t:(e.innerText||'').trim().slice(0,24),
                role:e.getAttribute('role'),ti:e.tabIndex,
                sel:e.getAttribute('aria-selected'),
                cls:(e.className||'').toString().slice(0,30)}));}"""))
            # tab picker dialog: open via keyboard-ish click, Escape, focus return
            p.locator("#tabAdd").click(); p.wait_for_timeout(700)
            print("PICKER open:", p.evaluate(r"""()=>{const e=document.activeElement;
              const dlg=[...document.querySelectorAll('[role=dialog],[role=menu],[role=listbox]')].find(e=>e.checkVisibility());
              return {focus:(e.getAttribute?.('aria-label')||e.placeholder||e.id||e.tagName),
                dlgRole:dlg?.getAttribute('role'),
                dlgLabel:dlg?.getAttribute('aria-label')||dlg?.getAttribute('aria-labelledby')};}"""))
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            print("PICKER ArrowDown focus:", p.evaluate(
                "()=>(document.activeElement.innerText||document.activeElement.id||document.activeElement.tagName).toString().trim().slice(0,50)"))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("PICKER after Escape focus:", p.evaluate(
                "()=>document.activeElement.id||(document.activeElement.innerText||'').trim().slice(0,40)||document.activeElement.tagName"))
            # settings + documents + automations + media keyboard entry
            for tool in ("settings.models", "create.documents",
                         "work.automations", "create.media", "create.image"):
                p.evaluate("()=>document.activeElement?.blur()"); p.wait_for_timeout(300)
                if not open_tool(p, tool): continue
                p.evaluate("()=>{const r=document.querySelector('#toolViewBody');"
                           "r.scrollTop=0;}")
                # tab from tool heading area: focus first focusable then walk 12
                p.evaluate(r"""()=>{const r=document.querySelector('#toolViewBody');
                  const f=r.querySelector('button,input,select,textarea,a[href],[tabindex]');
                  f?.focus();}""")
                seq = []
                for _ in range(12):
                    p.keyboard.press("Tab"); p.wait_for_timeout(100)
                    seq.append(p.evaluate(r"""()=>{const e=document.activeElement;
                      if(!e||e===document.body)return 'body';
                      const s=getComputedStyle(e);
                      return (e.getAttribute('aria-label')||e.innerText||e.placeholder||e.id||e.tagName)
                        .toString().trim().replace(/\s+/g,' ').slice(0,30)
                        +' outline:'+s.outlineStyle+'/'+s.outlineWidth
                        +' shadow:'+(s.boxShadow==='none'?'none':'yes')
                        +' inTool:'+!!e.closest('#toolViewBody');}"""))
                print(f"KEYS {tool}:"); [print("  ", s) for s in seq]
            print("pageerrors", errs); c.close()

        elif mode == "deep":
            # welcome + login in each theme (body-root contrast + targets)
            for theme in ("light", "dark", "oled"):
                c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
                p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1400)
                set_theme(p, theme)
                show(f"DEEP {theme} welcome", p.evaluate(CONTRAST))
                show(f"DEEP-TGT {theme} welcome", p.evaluate(TARGETS))
                try: p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(600)
                except Exception: pass
                set_theme(p, theme)
                show(f"DEEP {theme} login", p.evaluate(CONTRAST))
                show(f"DEEP-TGT {theme} login", p.evaluate(TARGETS))
                c.close()
            c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
            errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            login(p, furl, "fix30scr")
            # profile menu keyboard
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            print("PROFILE open:", p.evaluate(r"""()=>{const e=document.activeElement;
              const dlg=[...document.querySelectorAll('[role=dialog],[role=menu]')]
                .find(x=>x.checkVisibility());
              return {focus:(e.innerText||e.id||e.tagName).toString().trim().slice(0,40),
                dlg:dlg?.getAttribute('role'),
                label:dlg?.getAttribute('aria-label')||dlg?.getAttribute('aria-labelledby'),
                items:dlg?[...dlg.querySelectorAll('button,a,[role=menuitem]')]
                  .filter(x=>x.checkVisibility()).length:0};}"""))
            show("PROFILE contrast-dark", p.evaluate(
                "()=>{document.documentElement.dataset.theme='dark';return 1;}") and p.evaluate(CONTRAST))
            set_theme(p, "light")
            for key in ("ArrowDown", "ArrowDown", "ArrowUp"):
                p.keyboard.press(key); p.wait_for_timeout(200)
                print("PROFILE", key, p.evaluate(
                    "()=>(document.activeElement.innerText||document.activeElement.id||document.activeElement.tagName).toString().trim().slice(0,50)"))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("PROFILE after Escape focus:", p.evaluate(
                "()=>document.activeElement.id||document.activeElement.tagName"))
            # search chats overlay
            p.locator("#searchChats").click(); p.wait_for_timeout(500)
            p.locator("#searchChats").fill("spring"); p.wait_for_timeout(900)
            print("SEARCH typed:", p.evaluate(r"""()=>{
              const ov=[...document.querySelectorAll('[role=dialog],[role=listbox],[role=menu]')]
                .filter(x=>x.checkVisibility())
                .map(x=>x.getAttribute('role')+':'+(x.getAttribute('aria-label')||'')
                  +' items='+x.querySelectorAll('button,a,[role=option]').length);
              const inp=document.querySelector('#searchChats');
              return {ov,expanded:inp.getAttribute('aria-expanded'),
                controls:inp.getAttribute('aria-controls'),
                focus:document.activeElement.id};}"""))
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(300)
            print("SEARCH ArrowDown focus:", p.evaluate(
                "()=>(document.activeElement.innerText||document.activeElement.id||document.activeElement.tagName).toString().trim().slice(0,60)"))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("SEARCH after Escape focus:", p.evaluate(
                "()=>document.activeElement.id||document.activeElement.tagName"))
            # tab context menu
            if open_tool(p, "create.documents"):
                tab = p.locator(".tab.tab-active").first
                tab.click(button="right"); p.wait_for_timeout(600)
                print("TABCTX open:", p.evaluate(r"""()=>{
                  const m=[...document.querySelectorAll('[role=menu],[role=dialog]')]
                    .find(x=>x.checkVisibility());
                  return {focus:(document.activeElement.innerText||document.activeElement.tagName).toString().trim().slice(0,40),
                    menu:m?.getAttribute('role'),
                    label:m?.getAttribute('aria-label'),
                    items:m?[...m.querySelectorAll('button,[role=menuitem]')]
                      .filter(x=>x.checkVisibility())
                      .map(x=>(x.innerText||'').trim().slice(0,28)):[]};}"""))
                p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
                print("TABCTX ArrowDown:", p.evaluate(
                    "()=>(document.activeElement.innerText||document.activeElement.tagName).toString().trim().slice(0,50)"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print("TABCTX after Escape focus:", p.evaluate(
                    "()=>(document.activeElement.innerText||document.activeElement.id||document.activeElement.tagName).toString().trim().slice(0,50)"))
                # documents editor state
                try:
                    p.get_by_role("button", name="New blank").first.click()
                    p.wait_for_timeout(1500)
                except Exception as e: print("doc new err", str(e)[:120])
                show("DEEP documents-editor", p.evaluate(CONTRAST))
                show("DEEP-TGT documents-editor", p.evaluate(TARGETS))
                set_theme(p, "dark")
                show("DEEP documents-editor dark", p.evaluate(CONTRAST))
                set_theme(p, "light")
            # automation builder state
            p.evaluate("()=>document.activeElement?.blur()"); p.wait_for_timeout(250)
            if open_tool(p, "work.automations"):
                try:
                    p.get_by_role("button", name="New automation").first.click()
                    p.wait_for_timeout(1500)
                except Exception as e: print("auto new err", str(e)[:120])
                show("DEEP automation-builder", p.evaluate(CONTRAST))
                show("DEEP-TGT automation-builder", p.evaluate(TARGETS))
                set_theme(p, "dark")
                show("DEEP automation-builder dark", p.evaluate(CONTRAST))
                set_theme(p, "light")
                print("AUTO jargon:", p.evaluate(JARGON))
            # settings: every category, dark contrast + targets
            p.evaluate("()=>document.activeElement?.blur()"); p.wait_for_timeout(250)
            if open_tool(p, "settings.models"):
                cats = p.evaluate(r"""()=>[...document.querySelectorAll('#spCats button.sp-cat')]
                  .filter(e=>e.checkVisibility())
                  .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,40))""")
                print("SETTINGS cats:", cats)
                for cat in cats:
                    clicked = p.evaluate(r"""(cat)=>{
                      const b=[...document.querySelectorAll('#spCats button.sp-cat')]
                        .find(e=>e.checkVisibility()
                          &&(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,40)===cat);
                      if(b){b.click();return true;} return false;}""", cat)
                    if not clicked: continue
                    p.wait_for_timeout(900)
                    set_theme(p, "dark")
                    show("DEEP settings-dark [" + cat + "]", p.evaluate(CONTRAST))
                    set_theme(p, "light")
                    show("DEEP-TGT settings [" + cat + "]", p.evaluate(TARGETS))
            print("pageerrors", errs); c.close()
            # seeded sidebar chats: row actions + menu keyboard
            st, tok = base.api(burl, "/api/auth/login",
                {"username": "fix30scr", "password": "Probe-Test-Password-123"})
            token = (tok or {}).get("access_token") or (tok or {}).get("token")
            print("seed login", st, bool(token))
            if token:
                for title in ("Spring fair plan for the college demo",
                              "A very long chat title that keeps going and going to test the sidebar row truncation behaviour"):
                    print("seed chat", base.api(burl, "/api/chats",
                          {"title": title, "model": "mock::smoke-test"}, token=token)[0])
                c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix30scr"); p.wait_for_timeout(1200)
                print("SIDEBAR rows:", p.evaluate(r"""()=>{
                  const rows=[...document.querySelectorAll('.chat-history *')]
                    .filter(e=>e.checkVisibility()
                      &&/Spring fair|A very long chat/.test(e.innerText||'')
                      &&e.children.length<=3);
                  return rows.slice(0,6).map(e=>{const r=e.getBoundingClientRect();
                    return e.tagName+'.'+(e.className||'').toString().slice(0,34)
                      +' '+Math.round(r.width)+'x'+Math.round(r.height)
                      +' "'+(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,44)+'"'
                      +' title='+(e.title||'');});}"""))
                show("DEEP-TGT sidebar-seeded", p.evaluate(TARGETS))
                # keyboard: focus history, arrows
                p.evaluate("()=>document.querySelector('.chat-history')?.focus()")
                for key in ("ArrowDown", "ArrowDown", "Enter"):
                    p.keyboard.press(key); p.wait_for_timeout(450)
                    print("SIDEBAR", key, p.evaluate(
                        "()=>(document.activeElement.innerText||document.activeElement.id||document.activeElement.tagName).toString().trim().replace(/\\s+/g,' ').slice(0,60)"))
                c.close()

        elif mode == "extra":
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c=ctx(w,h,has_touch=touch,is_mobile=touch); p=c.new_page()
                p.set_default_timeout(8000)
                login(p,furl,"fix30scr")
                if open_tool(p,"settings.models"):
                    inp=p.locator(".sp-search input").first
                    inp.click(); inp.fill("theme"); p.wait_for_timeout(900)
                    print(f"SPSEARCH{w}",p.evaluate(r"""()=>{
                      const b=document.querySelector('.sp-search-clear');
                      const r=b?.getBoundingClientRect();
                      const cats=[...document.querySelectorAll('#spCats button')]
                        .filter(e=>e.checkVisibility()).length;
                      const rows=[...document.querySelectorAll('.sp-setting-row')]
                        .filter(e=>e.checkVisibility()).length;
                      return {clear:r?Math.round(r.width)+'x'+Math.round(r.height):null,
                        clearLabel:b?.getAttribute('aria-label'),cats,rows,
                        focus:document.activeElement.tagName};}"""))
                    p.keyboard.press("ArrowDown"); p.wait_for_timeout(300)
                    print(f"SPSEARCH{w} ArrowDown",p.evaluate(
                      "()=>(document.activeElement.innerText||document.activeElement.placeholder||document.activeElement.tagName).toString().trim().slice(0,50)"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(500)
                    print(f"SPSEARCH{w} Escape",p.evaluate(r"""()=>({
                      val:document.querySelector('.sp-search input')?.value,
                      focus:document.activeElement.tagName})"""))
                    # checkbox label row heights on this viewport
                    print(f"CHECKROWS{w}",p.evaluate(r"""()=>{
                      const out=[];
                      for(const l of document.querySelectorAll(
                        '#toolViewBody label:has(> input[type=checkbox]),#toolViewBody label:has(> input[type=radio])')){
                        if(!l.checkVisibility())continue;
                        const r=l.getBoundingClientRect();
                        out.push(Math.round(r.height)+' '+(l.innerText||'').trim().slice(0,34));
                        if(out.length>5)break;}
                      return out;}"""))
                p.evaluate("()=>document.activeElement?.blur()"); p.wait_for_timeout(250)
                if open_tool(p,"create.media"):
                    labels=p.evaluate(r"""()=>[...document.querySelectorAll('#toolViewBody button')]
                      .filter(e=>e.checkVisibility())
                      .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,34))
                      .filter(Boolean).slice(0,24)""")
                    print(f"MEDIA{w} buttons",labels)
                    show(f"MEDIA{w}",p.evaluate(CONTRAST))
                    show(f"MEDIA-TGT{w}",p.evaluate(TARGETS))
                c.close()
            # agents builder walk (desktop)
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl,"fix30scr")
            if open_tool(p,"work.agents"):
                print("AGENTS buttons",p.evaluate(r"""()=>[...document.querySelectorAll('#toolViewBody button')]
                  .filter(e=>e.checkVisibility())
                  .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,36))
                  .filter(Boolean).slice(0,30)"""))
                clicked=p.evaluate(r"""()=>{const b=[...document.querySelectorAll('#toolViewBody button')]
                  .find(e=>e.checkVisibility()&&/build an agent|new agent|create agent/i.test(e.innerText||''));
                  if(b){b.click();return b.innerText.trim();} return null;}""")
                print("AGENTS builder click",clicked); p.wait_for_timeout(1200)
                for step in range(4):
                    print(f"BUILDER step{step+1}",p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      const checks=[...root.querySelectorAll('label:has(> input[type=checkbox])')]
                        .filter(e=>e.checkVisibility())
                        .map(e=>Math.round(e.getBoundingClientRect().height)+' '+(e.innerText||'').trim().slice(0,30));
                      const btns=[...root.querySelectorAll('button')]
                        .filter(e=>e.checkVisibility())
                        .map(e=>(e.innerText||'').trim().slice(0,26)).filter(Boolean).slice(0,10);
                      return {checks:checks.slice(0,6),btns};}"""))
                    nxt=p.evaluate(r"""()=>{const b=[...document.querySelectorAll('#toolViewBody button')]
                      .find(e=>e.checkVisibility()&&/^(next|continue)$/i.test((e.innerText||'').trim()));
                      if(b){b.click();return true;} return false;}""")
                    if not nxt: break
                    p.wait_for_timeout(800)
            c.close()

        elif mode == "verify30":
            st, tok = base.api(burl, "/api/auth/register",
                {"username": "fix30scr", "password": "Probe-Test-Password-123"})
            st, tok = base.api(burl, "/api/auth/login",
                {"username": "fix30scr", "password": "Probe-Test-Password-123"})
            token = (tok or {}).get("access_token") or (tok or {}).get("token")
            for title in ("Spring fair plan", "Winter budget notes"):
                print("seed", base.api(burl, "/api/chats",
                      {"title": title, "model": "mock::smoke-test"}, token=token)[0])
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c=ctx(w,h,has_touch=touch,is_mobile=touch); p=c.new_page()
                p.set_default_timeout(8000)
                login(p,furl,"fix30scr"); p.wait_for_timeout(1200)
                if w==1440:
                    p.locator("#searchChats").click()
                    p.locator("#searchChats").fill("Spring"); p.wait_for_timeout(900)
                    print("SEARCH rows",p.evaluate(
                      "()=>[...document.querySelectorAll('.chat-item')].filter(e=>e.checkVisibility()).map(e=>e.getAttribute('aria-label'))"))
                    p.keyboard.press("ArrowDown"); p.wait_for_timeout(350)
                    print("SEARCH ArrowDown focus",p.evaluate(
                      "()=>document.activeElement.getAttribute('aria-label')||document.activeElement.id"))
                    p.keyboard.press("ArrowUp"); p.wait_for_timeout(250)
                    p.locator("#searchChats").click(); p.wait_for_timeout(250)
                    p.keyboard.press("Escape"); p.wait_for_timeout(700)
                    print("SEARCH Escape",p.evaluate(r"""()=>({
                      val:document.querySelector('#searchChats').value,
                      rows:[...document.querySelectorAll('.chat-item')]
                        .filter(e=>e.checkVisibility()).length,
                      focus:document.activeElement.id})"""))
                if open_tool(p,"settings.models"):
                    inp=p.locator(".sp-search input").first
                    inp.click(); inp.fill("theme"); p.wait_for_timeout(800)
                    print(f"SPCLEAR{w}",p.evaluate(r"""()=>{
                      const b=document.querySelector('.sp-search-clear');
                      const r=b.getBoundingClientRect();
                      return Math.round(r.width)+'x'+Math.round(r.height);}"""))
                p.evaluate("()=>document.activeElement?.blur()"); p.wait_for_timeout(250)
                if open_tool(p,"work.agents"):
                    p.evaluate(r"""()=>{const b=[...document.querySelectorAll('#toolViewBody button')]
                      .find(e=>e.checkVisibility()&&(e.innerText||'').trim()==='New agent');
                      b?.click();}""")
                    p.wait_for_timeout(1300)
                    print(f"AGENTFORM{w}",p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      const checks=[...root.querySelectorAll('label.popover-check')]
                        .filter(e=>e.checkVisibility())
                        .map(e=>Math.round(e.getBoundingClientRect().height)+' '+(e.innerText||'').trim().slice(0,26));
                      const text=root.innerText;
                      return {checks:checks.slice(0,4),
                        snake:(text.match(/.{0,40}(web_search|read_file|run_bash).{0,40}/)||[])[0]||false,
                        sysPrompt:/system prompt/i.test(text),
                        plain:/Search the web/.test(text)&&/Instructions for this agent/.test(text)};}"""))
                p.evaluate("()=>document.activeElement?.blur()"); p.wait_for_timeout(250)
                if open_tool(p,"work.automations"):
                    try:
                        p.get_by_role("button",name="New automation").first.click()
                        p.wait_for_timeout(1200)
                    except Exception as e: print("auto err",str(e)[:100])
                    print(f"AUTO{w}",p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      const opts=[...root.querySelectorAll('#autoTrigger option')].map(o=>o.textContent);
                      const checks=[...root.querySelectorAll('label.popover-check')]
                        .filter(e=>e.checkVisibility())
                        .map(e=>Math.round(e.getBoundingClientRect().height));
                      return {opts,checkRows:checks.slice(0,3),
                        cron:/cron/i.test(root.innerText)};}"""))
                c.close()
        elif mode == "verify":
            c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
            login(p, furl, "fix30scr")
            for theme, accent, hc in [("dark", None, False), ("oled", None, False),
                                      ("dark", "blue", False), ("light", None, False)]:
                set_theme(p, theme, accent, hc)
                show(f"VERIFY {theme}{'/'+accent if accent else ''} shell",
                     p.evaluate(CONTRAST))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            set_theme(p, theme, accent, hc)
                            show(f"VERIFY {theme} " + tool, p.evaluate(CONTRAST))
                            show(f"VERIFY-TGT {theme} " + tool, p.evaluate(TARGETS))
                    except Exception as e:
                        print("verify err", tool, str(e)[:130], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
